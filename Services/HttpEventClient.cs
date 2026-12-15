using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using RegistrationService.Dtos;
using RegistrationService.Exceptions;

namespace RegistrationService.Services;

/// Event Service cagrisinin toplam sure butcesi (butun denemeler + aralarindaki beklemeler).
/// Gateway istegi kendi suresi dolunca keser (REQUEST_TIMEOUT_MS, varsayilan 5 sn); bu butce ondan
/// kisa oldugu surece kullanici gateway'in 504'u yerine bizim anlasilir 503 cevabimizi alir.
public record EventClientOptions(TimeSpan TotalTimeout)
{
    public static readonly EventClientOptions Default = new(TimeSpan.FromSeconds(4.5));
}

public class HttpEventClient : IEventClient
{
    private readonly HttpClient _http;
    private readonly TimeSpan _totalTimeout;
    private const int MaxRetries = 3;

    public HttpEventClient(HttpClient http, EventClientOptions? options = null)
    {
        _http = http;
        _totalTimeout = (options ?? EventClientOptions.Default).TotalTimeout;
    }

    public async Task<EventInfo?> GetEventAsync(int eventId, CancellationToken ct = default)
    {
        // ct: kullanici istegi iptal ederse. budget: toplam sure dolarsa.
        using var budget = CancellationTokenSource.CreateLinkedTokenSource(ct);
        budget.CancelAfter(_totalTimeout);

        for (int attempt = 1; attempt <= MaxRetries; attempt++)
        {
            try
            {
                var res = await _http.GetAsync($"/events/{eventId}", budget.Token);

                if (res.StatusCode == HttpStatusCode.NotFound)
                    return null;

                if (!res.IsSuccessStatusCode)
                {
                    // Sadece 5xx sunucu hatalarinda veya 408/429 durumlarinda yeniden dene
                    bool isTransientStatus = (int)res.StatusCode >= 500
                        || res.StatusCode == HttpStatusCode.RequestTimeout
                        || res.StatusCode == HttpStatusCode.TooManyRequests;

                    if (isTransientStatus && attempt < MaxRetries)
                    {
                        await WaitBeforeRetryAsync(attempt, budget.Token, ct);
                        continue;
                    }

                    throw new ServiceUnavailableException("EVENT_SERVICE_ERROR",
                        $"Event Service returned {(int)res.StatusCode}.");
                }

                return await res.Content.ReadFromJsonAsync<EventInfo>(cancellationToken: budget.Token)
                    ?? throw new ServiceUnavailableException("EVENT_SERVICE_INVALID_RESPONSE",
                        "Event Service returned an empty response.");
            }
            catch (Exception ex) when (ex is HttpRequestException || (ex is OperationCanceledException && !ct.IsCancellationRequested))
            {
                // Baglanti hatasi, deneme basina timeout (HttpClient.Timeout) ya da toplam sure doldu
                if (attempt == MaxRetries || budget.IsCancellationRequested)
                    throw Unavailable();

                await WaitBeforeRetryAsync(attempt, budget.Token, ct);
            }
            catch (Exception ex) when (ex is JsonException or NotSupportedException)
            {
                // Event Service 200 dondu ama govde beklenen JSON degil: retry yapmadan 503 don
                throw new ServiceUnavailableException("EVENT_SERVICE_INVALID_RESPONSE",
                    "Event Service returned an invalid response.");
            }
        }

        throw Unavailable();
    }

    private static async Task WaitBeforeRetryAsync(int attempt, CancellationToken budget, CancellationToken ct)
    {
        try
        {
            await Task.Delay(TimeSpan.FromMilliseconds(100 * attempt), budget);
        }
        catch (OperationCanceledException) when (!ct.IsCancellationRequested)
        {
            // Beklerken toplam sure doldu
            throw Unavailable();
        }
    }

    private static ServiceUnavailableException Unavailable() =>
        new("EVENT_SERVICE_UNAVAILABLE", "Event Service is unreachable or timed out after retries.");
}
