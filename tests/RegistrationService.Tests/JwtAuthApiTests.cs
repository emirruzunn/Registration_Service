using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.Data.Sqlite;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.DependencyInjection.Extensions;
using RegistrationService.Auth;
using RegistrationService.Data;
using RegistrationService.Dtos;
using RegistrationService.Services;
using RegistrationService.Tests.Fakes;

namespace RegistrationService.Tests;

/// JWT_SECRET verildiginde servis Gateway'i atlayan istekleri reddediyor mu?
/// Token'lar Auth Service (JJWT) ile ayni bicimde elle imzalanir.
public class JwtAuthApiTests : IDisposable
{
    private const string Secret = "test-anahtari-en-az-64-karakter-olmali-0123456789abcdef0123456789abcdef";

    private readonly SqliteConnection _conn = new("Data Source=:memory:");
    private readonly WebApplicationFactory<Program> _factory;
    private readonly HttpClient _client;

    public JwtAuthApiTests()
    {
        _conn.Open();
        _factory = new WebApplicationFactory<Program>().WithWebHostBuilder(b =>
        {
            b.UseEnvironment("Testing");
            b.ConfigureServices(services =>
            {
                services.RemoveAll<DbContextOptions<RegistrationDbContext>>();
                services.AddDbContext<RegistrationDbContext>(o => o.UseSqlite(_conn));
                services.RemoveAll<IEventClient>();
                services.AddSingleton<IEventClient>(new FakeEventClient().WithEvent(31, capacity: 100));
                services.RemoveAll<AuthSettings>();
                services.AddSingleton(new AuthSettings(Secret));
            });
        });
        _client = _factory.CreateClient();
    }

    public void Dispose()
    {
        _client.Dispose();
        _factory.Dispose();
        _conn.Dispose();
    }

    // Auth Service'in urettigi token'in aynisi: sub, userId, role, name, iat, exp
    private static string Token(int userId, string role = "STUDENT", string secret = Secret,
        string alg = "HS512", int expiresInSeconds = 3600)
    {
        static string B64(byte[] b) => Convert.ToBase64String(b).TrimEnd('=').Replace('+', '-').Replace('/', '_');
        var now = DateTimeOffset.UtcNow.ToUnixTimeSeconds();
        var header = B64(JsonSerializer.SerializeToUtf8Bytes(new { alg }));
        var payload = B64(JsonSerializer.SerializeToUtf8Bytes(new Dictionary<string, object>
        {
            ["sub"] = $"user{userId}@campushub.test", ["userId"] = userId, ["role"] = role,
            ["name"] = "Test", ["iat"] = now - 10, ["exp"] = now + expiresInSeconds
        }));
        var data = Encoding.ASCII.GetBytes($"{header}.{payload}");
        var key = Encoding.UTF8.GetBytes(secret);
        byte[] sig = alg switch
        {
            "HS256" => HMACSHA256.HashData(key, data),
            "HS384" => HMACSHA384.HashData(key, data),
            _ => HMACSHA512.HashData(key, data)
        };
        return $"{header}.{payload}.{B64(sig)}";
    }

    private async Task<HttpResponseMessage> Send(HttpMethod method, string url, string? token, object? body = null)
    {
        var req = new HttpRequestMessage(method, url);
        if (token is not null) req.Headers.Authorization = new AuthenticationHeaderValue("Bearer", token);
        if (body is not null) req.Content = JsonContent.Create(body);
        return await _client.SendAsync(req);
    }

    private static async Task<string?> ErrorCode(HttpResponseMessage res) =>
        (await res.Content.ReadFromJsonAsync<ErrorResponse>())?.Error;

    [Fact]
    public async Task TokenYoksa_401()
    {
        var res = await Send(HttpMethod.Post, "/registrations", null, new { userId = 42, eventId = 31 });

        Assert.Equal(HttpStatusCode.Unauthorized, res.StatusCode);
        Assert.Equal("UNAUTHORIZED", await ErrorCode(res));
    }

    [Fact]
    public async Task BaskaAnahtarlaImzalanmisToken_401()
    {
        var forged = Token(42, secret: "saldirganin-anahtari-0123456789abcdef0123456789abcdef0123456789abcdef");

        var res = await Send(HttpMethod.Get, "/registrations?userId=42", forged);

        Assert.Equal(HttpStatusCode.Unauthorized, res.StatusCode);
    }

    [Fact]
    public async Task SuresiDolmusToken_401()
    {
        var res = await Send(HttpMethod.Get, "/registrations?userId=42", Token(42, expiresInSeconds: -120));

        Assert.Equal(HttpStatusCode.Unauthorized, res.StatusCode);
    }

    [Fact]
    public async Task Health_TokenIstemez()
    {
        var res = await _client.GetAsync("/health");

        Assert.Equal(HttpStatusCode.OK, res.StatusCode);
    }

    [Theory]
    [InlineData("HS256")]
    [InlineData("HS384")]
    [InlineData("HS512")]
    public async Task GecerliToken_KendiAdinaKayit_201(string alg)
    {
        var res = await Send(HttpMethod.Post, "/registrations", Token(42, alg: alg), new { userId = 42, eventId = 31 });

        Assert.Equal(HttpStatusCode.Created, res.StatusCode);
    }

    [Fact]
    public async Task BaskasiAdinaKayit_403()
    {
        var res = await Send(HttpMethod.Post, "/registrations", Token(42), new { userId = 7, eventId = 31 });

        Assert.Equal(HttpStatusCode.Forbidden, res.StatusCode);
        Assert.Equal("FORBIDDEN", await ErrorCode(res));
    }

    [Fact]
    public async Task BaskasininKayitlariniListeleme_403_KendininkiniListeleme_200()
    {
        await Send(HttpMethod.Post, "/registrations", Token(7), new { userId = 7, eventId = 31 });

        var other = await Send(HttpMethod.Get, "/registrations?userId=7", Token(42));
        var all = await Send(HttpMethod.Get, "/registrations", Token(42));
        var own = await Send(HttpMethod.Get, "/registrations?userId=42", Token(42));

        Assert.Equal(HttpStatusCode.Forbidden, other.StatusCode);
        Assert.Equal(HttpStatusCode.Forbidden, all.StatusCode);
        Assert.Equal(HttpStatusCode.OK, own.StatusCode);
    }

    [Fact]
    public async Task BaskasininKaydiniIptal_403_AdminIptalEdebilir_200()
    {
        var created = await (await Send(HttpMethod.Post, "/registrations", Token(7), new { userId = 7, eventId = 31 }))
            .Content.ReadFromJsonAsync<RegistrationResponse>();

        var byOther = await Send(HttpMethod.Delete, $"/registrations/{created!.RegistrationId}", Token(42));
        var byAdmin = await Send(HttpMethod.Delete, $"/registrations/{created.RegistrationId}", Token(1, role: "SYSTEM_ADMIN"));

        Assert.Equal(HttpStatusCode.Forbidden, byOther.StatusCode);
        Assert.Equal(HttpStatusCode.OK, byAdmin.StatusCode);
    }

    [Fact]
    public async Task BaskasininKaydiniGoruntuleme_403()
    {
        var created = await (await Send(HttpMethod.Post, "/registrations", Token(7), new { userId = 7, eventId = 31 }))
            .Content.ReadFromJsonAsync<RegistrationResponse>();

        var res = await Send(HttpMethod.Get, $"/registrations/{created!.RegistrationId}", Token(42));

        Assert.Equal(HttpStatusCode.Forbidden, res.StatusCode);
    }
}
