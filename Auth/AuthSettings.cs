using System.Security.Claims;
using RegistrationService.Exceptions;

namespace RegistrationService.Auth;

/// JWT_SECRET verilirse /registrations istekleri gecerli bir Bearer token ister.
/// Anahtar Auth (Grup 2) ve Gateway (Grup 1) ile AYNI olmalidir; Gateway kullanicinin token'ini
/// bize zaten iletiyor (Authorization basligi).
/// Verilmezse (lokal gelistirme, testler) kontrol yapilmaz ve guvenlik sadece Gateway'e kalir.
///
/// Neden: Servis Render'da herkese acik bir adreste calisiyor. Token kontrolu olmazsa adresi bilen
/// herkes Gateway'i atlayip istedigi userId adina kayit acabilir, baskasinin kaydini iptal edebilir.
public record AuthSettings(string? JwtSecret)
{
    public bool Enabled => !string.IsNullOrWhiteSpace(JwtSecret);
}

/// Token'daki kullaniciya gore yetki kontrolleri (Gateway'deki kurallarin aynisi).
public static class Access
{
    public const string AdminRole = "SYSTEM_ADMIN";

    public static int? UserId(ClaimsPrincipal user) =>
        int.TryParse(user.FindFirst("userId")?.Value, out var id) ? id : null;

    public static bool IsAdmin(ClaimsPrincipal user) => user.FindFirst("role")?.Value == AdminRole;

    /// Kontrol aciksa: istek sahibi bu kullanici degilse ve admin degilse 403.
    public static void EnsureSelfOrAdmin(AuthSettings settings, ClaimsPrincipal user, int userId, string message)
    {
        if (!settings.Enabled || IsAdmin(user) || UserId(user) == userId)
            return;
        throw new ForbiddenException("FORBIDDEN", message);
    }
}
