# Registration Service – Mimari (Grup 4)

CampusHub'da kullanıcıların etkinliklere kayıt olması, kayıtların listelenmesi ve iptal edilmesi bu servisin işidir. Servis C# / ASP.NET Core 8 ile yazıldı ve kendi SQLite veritabanını kullanır.

Diğer gruplar için API ayrıntıları: [api-contract.md](api-contract.md).

## 1. Sistemdeki yeri

```mermaid
flowchart LR
    B["Web tarayıcı"] --> G["Web / API Gateway<br/>Grup 1"]
    G -->|"POST/GET/DELETE /registrations"| R["Registration Service<br/>Grup 4 · C#"]
    R -->|"GET /events/{id}"| E["Club / Event Service<br/>Grup 3"]
    R --- DB[("registrations.db<br/>SQLite")]
    E --- EDB[("event veritabanı")]
```

Kapsamın temel kuralına (madde 6) uyulur: Registration Service Event Service'in veritabanına **erişmez**, etkinlik bilgisini yalnızca `GET /events/{id}` ile alır. Kendi veritabanına da başka servis erişmez.

## 2. Katmanlar

```mermaid
flowchart TD
    P["Program.cs<br/>ayar · DI · middleware · başlatma"] -. bağlar .-> C
    M["ErrorHandlingMiddleware<br/>ortak hata formatı"] --> C
    C["RegistrationsController<br/>HealthController"] --> S["RegistrationAppService<br/>iş kuralları"]
    S --> RP["RegistrationRepository<br/>veri erişimi"]
    S --> EC["HttpEventClient<br/>Event Service çağrısı"]
    RP --> DBC["RegistrationDbContext<br/>EF Core + SQLite"]
```

| Katman | Dosya | Sorumluluk |
|---|---|---|
| Başlatma | `Program.cs` | Ortam değişkenlerini okur, bileşenleri dependency injection ile bağlar, veritabanını oluşturur, sunucuyu başlatır. İş mantığı içermez (kapsam 26–27). |
| Controller | `Controllers/` | HTTP isteğini alır, girdiyi doğrular, servisi çağırır, durum kodunu döner. |
| Service | `Services/RegistrationService.cs` | Kayıt kuralları: etkinlik var mı, zaten kayıtlı mı, kapasite dolu mu, iptal/yeniden kayıt. |
| Event istemcisi | `Services/HttpEventClient.cs` | Event Service'e HTTP çağrısı, timeout ve retry, hata durumlarını kendi hata kodlarımıza çevirme. |
| Repository | `Repositories/` | Veritabanı sorguları ve transaction. Service katmanı EF Core'u doğrudan görmez. |
| Veri | `Data/`, `Models/` | Tablo tanımı, indeksler. |
| DTO | `Dtos/` | API'nin istek/cevap nesneleri ve ortak hata formatı. |
| Hata | `Exceptions/`, `Middleware/` | Uygulama hataları (`NotFoundException` → 404 vb.) ve hepsini tek formatta döndüren middleware. |

Her katman bir **interface** üzerinden kullanılır (`IRegistrationService`, `IRegistrationRepository`, `IEventClient`). Testlerde gerçek Event Service yerine `FakeEventClient` bu sayede takılabiliyor.

## 3. Kayıt akışı (`POST /registrations`)

```mermaid
sequenceDiagram
    participant G as Gateway
    participant C as Controller
    participant S as Service
    participant E as Event Service
    participant DB as SQLite
    G->>C: POST /registrations {userId, eventId}
    C->>C: Girdi geçerli mi? (değilse 400)
    C->>S: RegisterAsync
    S->>E: GET /events/{eventId} (en fazla 3 deneme, toplam 4,5 sn)
    alt etkinlik yok
        E-->>S: 404
        S-->>G: 404 EVENT_NOT_FOUND
    else Event Service kapalı / hatalı
        S-->>G: 503 EVENT_SERVICE_*
    end
    E-->>S: 200 {id, title, capacity}
    S->>DB: BEGIN IMMEDIATE
    S->>DB: Kullanıcının bu etkinlikte kaydı var mı?
    S->>DB: Aktif kayıt sayısı capacity'den az mı?
    S->>DB: INSERT (ya da iptal edilmiş kaydı yeniden aktif et)
    S->>DB: COMMIT
    S-->>G: 201 {registrationId, userId, eventId, status}
```

HTTP çağrısı transaction'ın **dışında** yapılır, böylece Event Service yavaşken veritabanı kilitli kalmaz.

## 4. Veri modeli

Tablo: `Registrations`

| Alan | Tip | Not |
|---|---|---|
| `Id` | int | Birincil anahtar (`registrationId`) |
| `UserId` | int | Auth Service'teki kullanıcı id'si (o servise sorulmaz) |
| `EventId` | int | Event Service'teki etkinlik id'si |
| `Status` | metin | `REGISTERED` / `CANCELLED` |
| `CreatedAt` | tarih | UTC |
| `CancelledAt` | tarih, boş olabilir | İptal zamanı |

- `(UserId, EventId)` üzerinde **unique indeks**: aynı kullanıcı aynı etkinliğe veritabanı seviyesinde de iki kez yazılamaz.
- `EventId` üzerinde indeks: kapasite sayımı hızlı olsun diye.
- İptal kaydı silmez, `Status`'u `CANCELLED` yapar. Aynı kullanıcı tekrar kayıt olursa aynı satır yeniden `REGISTERED` olur.

## 5. Hata yönetimi

Servis katmanı hataları **exception** olarak fırlatır; `ErrorHandlingMiddleware` bunları yakalayıp kapsamdaki ortak formatta döner:

```json
{ "error": "EVENT_FULL", "message": "Event 31 is full." }
```

| Exception | HTTP | Örnek kodlar |
|---|---|---|
| `BadRequestException` | 400 | `INVALID_INPUT` |
| `NotFoundException` | 404 | `EVENT_NOT_FOUND`, `REGISTRATION_NOT_FOUND` |
| `ConflictException` | 409 | `ALREADY_REGISTERED`, `EVENT_FULL`, `ALREADY_CANCELLED` |
| `ServiceUnavailableException` | 503 | `EVENT_SERVICE_UNAVAILABLE`, `EVENT_SERVICE_ERROR`, `EVENT_SERVICE_INVALID_RESPONSE` |
| Diğer her şey | 500 | `INTERNAL_ERROR` (loglanır, servis çökmez) |

## 6. Dayanıklılık (kapsam madde 37–38)

| Beklenti | Nasıl sağlandı |
|---|---|
| Servis çalışmıyorsa uygun hata mesajı | Event Service kapalıysa 503 `EVENT_SERVICE_UNAVAILABLE` |
| Sonsuz bekleme yok | En fazla 3 deneme (100 ms, 200 ms ara), hepsi birlikte en fazla 4,5 sn: Gateway'in 5 sn'lik süresi dolmadan 503 döner |
| Geçici hatalarda tekrar deneme | 5xx, 408, 429, bağlantı hatası ve timeout'ta retry; 404 ve bozuk JSON'da retry yok |
| Yanlış input → 400 | `userId`/`eventId` ≥ 1 olmalı, bozuk JSON da 400 |
| Olmayan kayıt → 404 | `REGISTRATION_NOT_FOUND`, `EVENT_NOT_FOUND` |
| Aynı etkinliğe iki kez kayıt engellenir | Servis kontrolü + transaction + unique indeks (üç katman) |
| Servis beklenmeyen durumda çökmez | Middleware her exception'ı yakalar, 500 döner |

**Eşzamanlı istekler:** Kontrol + kayıt adımları tek transaction'da çalışır. SQLite'ta EF Core transaction'ı `BEGIN IMMEDIATE` ile başlar; ikinci istek ilki bitene kadar bekler. Böylece son 1 yer kalmışken iki kişi aynı anda kayıt olamaz. Bu davranış `EsZamanliKayitTests` ile test edilir (kapasitesi 1 olan etkinliğe 10 eşzamanlı istek → tam 1 kayıt).
PostgreSQL bunu kendiliğinden yapmadığı için (READ COMMITTED) transaction başında etkinlik bazlı kilit alınır: `pg_advisory_xact_lock(eventId)`. Aynı etkinliğe gelen kayıtlar sıraya girer, farklı etkinlikler birbirini beklemez. `PostgresTests` aynı senaryoları gerçek PostgreSQL'de dener.

## 7. Çalıştırma ve dağıtım

| Ortam değişkeni | Varsayılan (Docker) |
|---|---|
| `PORT` | `8004` |
| `DB_PATH` | `/app/data/registrations.db` |
| `EVENT_SERVICE_URL` | `http://club-event-service:8003` |
| `EVENT_SERVICE_TIMEOUT_SECONDS` | `5` |
| `EVENT_SERVICE_TOTAL_TIMEOUT_SECONDS` | `4.5` |
| `DATABASE_URL` | – (verilirse SQLite yerine PostgreSQL) |
| `DB_SCHEMA` | `registration` |

- **Ortak veritabanı:** Grup 2, 3 ve 4 tek PostgreSQL sunucusunu paylaşır; her servis kendi schema'sındadır (bizimki `registration`), başka schema'daki tabloya erişilmez (kapsam madde 6 ve 28). Tablo açılışta yoksa oluşturulur; `EnsureCreated` kullanılmaz çünkü veritabanında başka grupların tabloları varsa hiçbir şey yapmaz.
- **Render:** `render.yaml` ve adım adım rehber [deploy.md](deploy.md).
- **Dockerfile:** İki aşamalı (SDK ile derle → sadece ASP.NET runtime ile çalıştır), root olmayan `app` kullanıcısı, `/health`'i kontrol eden `HEALTHCHECK`, veritabanı `/app/data` volume'unda.
- **Lokal deneme:** `docker compose up -d --build` servisi nginx ile yazılmış **sahte bir Event Service** ile birlikte başlatır (Grup 3 hazır olmadan uçtan uca test için).
- **Entegrasyon:** `campushub-integration` compose tanımı [api-contract.md](api-contract.md#6-entegrasyon-compose-tanımı) içinde.

## 8. Test stratejisi

xUnit ile `tests/RegistrationService.Tests` altında:

| Sınıf | Ne test eder |
|---|---|
| `RegistrationAppServiceTests` | İş kuralları (kayıt, 404, 409, kapasite, iptal, yeniden kayıt, 503) |
| `HttpEventClientTests` | Event Service cevaplarına göre davranış (200, 404, 500, bozuk JSON, bağlantı hatası, timeout) |
| `ApiTests` | Servis bellekte ayağa kaldırılıp gerçek HTTP istekleriyle: durum kodları, filtreler, hata formatı |
| `RegistrationRepositoryTests` | Unique indeks ihlali → 409, transaction geri alma |
| `EsZamanliKayitTests` | Eşzamanlı isteklerde kapasite aşılmaması ve çift kayıt olmaması |
| `DatabaseSetupTests` | Render'ın `postgres://` adresinin çevrilmesi, schema adı kontrolü, tablonun kendi schema'sında oluşması |
| `PostgresTests` | Gerçek PostgreSQL'de: başka grubun tabloları varken tablo oluşturma, eşzamanlı kayıt, unique ihlali → 409 |

Testler dış servise bağlanmaz: Event Service yerine `FakeEventClient`, veritabanı olarak bellekte SQLite kullanılır.
`PostgresTests` yalnızca `TEST_DATABASE_URL` tanımlıysa çalışır; CI bunun için geçici bir PostgreSQL container'ı açar.

## 9. Geliştirme süreci

```
feature branch → Pull Request → CI (test + docker build) → review (1 onay) → merge → main
```

- `main` korumalı: doğrudan push yok, PR için 1 onay ve yeşil CI (`test`) zorunlu, kuralı admin de atlayamaz.
- CI (`.github/workflows/ci.yml`) her PR'da testleri çalıştırır, Docker imajını derler ve güncel OpenAPI dokümanını artifact olarak üretir.

## 10. Bilinen sınırlamalar

- **Kimlik doğrulama yok:** `userId` Gateway'den geldiği gibi kabul edilir; Gateway'in token'daki kullanıcıyı göndermesi gerekir.
- **Kullanıcı varlığı kontrol edilmez:** Auth Service'e "bu kullanıcı var mı?" diye sorulmuyor (kapsam bunu zorunlu tutmuyor).
- **SQLite tek makine için:** Birden fazla kopya ya da kalıcı bulut verisi için `DATABASE_URL` ile PostgreSQL kullanılmalı.
- **Live Data Service'e olay gönderilmiyor:** Kayıt olayları canlı dashboard'a iletilmiyor (kapsamda zorunlu değil).
