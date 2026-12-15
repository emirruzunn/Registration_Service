using System.Text;
using Microsoft.AspNetCore.Authentication.JwtBearer;
using Microsoft.EntityFrameworkCore;
using Microsoft.IdentityModel.Tokens;
using Microsoft.OpenApi.Models;
using RegistrationService.Auth;
using RegistrationService.Data;
using RegistrationService.Exceptions;
using RegistrationService.Middleware;
using RegistrationService.Repositories;
using RegistrationService.Services;

var builder = WebApplication.CreateBuilder(args);

// configuration (ortam degiskenleri: bkz. .env.example)
var dbPath = builder.Configuration["DB_PATH"] ?? "registrations.db";
// DATABASE_URL verilirse ortak PostgreSQL kullanilir (Render'daki "External Database URL")
var databaseUrl = builder.Configuration["DATABASE_URL"];
var usePostgres = !string.IsNullOrWhiteSpace(databaseUrl);
var dbSchema = usePostgres
    ? DatabaseSetup.ValidateSchemaName(builder.Configuration["DB_SCHEMA"] ?? DatabaseSetup.DefaultSchema)
    : null;
var eventServiceUrl = builder.Configuration["EVENT_SERVICE_URL"] ?? "http://localhost:8003";
var eventServiceTimeout = builder.Configuration.GetValue("EVENT_SERVICE_TIMEOUT_SECONDS", 5);
// Butun denemelerin toplam suresi. Gateway'in REQUEST_TIMEOUT_MS'inden (varsayilan 5 sn) kisa olmali.
var eventServiceTotalTimeout = builder.Configuration.GetValue("EVENT_SERVICE_TOTAL_TIMEOUT_SECONDS", 4.5);
var port = builder.Configuration["PORT"] ?? "8004";
builder.WebHost.UseUrls($"http://0.0.0.0:{port}");

// database + repository + service (dependency injection)
builder.Services.AddSingleton(new DatabaseSettings(dbSchema));
builder.Services.AddDbContext<RegistrationDbContext>(o =>
{
    if (usePostgres)
        o.UseNpgsql(DatabaseSetup.ToNpgsqlConnectionString(databaseUrl!));
    else
        o.UseSqlite($"Data Source={dbPath}");
});
builder.Services.AddScoped<IRegistrationRepository, RegistrationRepository>();
builder.Services.AddScoped<IRegistrationService, RegistrationAppService>();
builder.Services.AddSingleton(new EventClientOptions(TimeSpan.FromSeconds(eventServiceTotalTimeout)));
builder.Services.AddHttpClient<IEventClient, HttpEventClient>(c =>
{
    c.BaseAddress = new Uri(eventServiceUrl);
    c.Timeout = TimeSpan.FromSeconds(eventServiceTimeout); // sonsuz bekleme yok
});

// Token kontrolu (JWT_SECRET verilirse). Anahtar Auth ve Gateway ile ayni olmali.
builder.Services.AddSingleton(new AuthSettings(builder.Configuration["JWT_SECRET"]));
builder.Services.AddAuthentication(JwtBearerDefaults.AuthenticationScheme).AddJwtBearer();
builder.Services.AddOptions<JwtBearerOptions>(JwtBearerDefaults.AuthenticationScheme)
    .Configure<AuthSettings>((o, auth) =>
    {
        o.MapInboundClaims = false; // "userId" ve "role" claim'leri oldugu gibi kalsin
        if (!auth.Enabled) return;
        o.TokenValidationParameters = new TokenValidationParameters
        {
            ValidateIssuer = false,   // Auth servisi issuer/audience koymuyor
            ValidateAudience = false,
            ValidateLifetime = true,
            ClockSkew = TimeSpan.FromSeconds(30),
            IssuerSigningKey = new SymmetricSecurityKey(Encoding.UTF8.GetBytes(auth.JwtSecret!)),
            // Auth (JJWT) algoritmayi anahtar uzunluguna gore seciyor: ucunu de kabul et
            ValidAlgorithms = [SecurityAlgorithms.HmacSha256, SecurityAlgorithms.HmacSha384, SecurityAlgorithms.HmacSha512]
        };
    });

builder.Services.AddControllers()
    .ConfigureApiBehaviorOptions(o => o.SuppressModelStateInvalidFilter = true);
builder.Services.AddEndpointsApiExplorer();
builder.Services.AddSwaggerGen(o => o.SwaggerDoc("v1", new OpenApiInfo
{
    Title = "CampusHub Registration Service",
    Version = "1.0.0",
    Description = "Etkinlik kayit mikroservisi (Grup 4). Hata formati: { \"error\": \"...\", \"message\": \"...\" }"
}));

var app = builder.Build();

using (var scope = app.Services.CreateScope())
    DatabaseSetup.Initialize(scope.ServiceProvider.GetRequiredService<RegistrationDbContext>());

app.Logger.LogInformation("Veritabani: {Database}, Event Service: {EventService}",
    usePostgres ? $"PostgreSQL (schema {dbSchema})" : $"SQLite ({dbPath})", eventServiceUrl);

app.UseMiddleware<ErrorHandlingMiddleware>();

var authSettings = app.Services.GetRequiredService<AuthSettings>();
if (authSettings.Enabled)
{
    app.UseAuthentication();
    // /registrations gecerli token olmadan cagrilamaz (/health ve /swagger acik)
    app.Use(async (ctx, next) =>
    {
        if (ctx.Request.Path.StartsWithSegments("/registrations") && ctx.User.Identity?.IsAuthenticated != true)
            throw new UnauthorizedException("UNAUTHORIZED", "A valid Bearer token is required.");
        await next();
    });
}
app.Logger.LogInformation("Token kontrolu: {Durum}", authSettings.Enabled ? "acik (JWT_SECRET verildi)" : "kapali (sadece Gateway)");
app.UseSwagger();
app.UseSwaggerUI();
app.UseDefaultFiles();
app.UseStaticFiles();
app.MapControllers();
app.Run();
