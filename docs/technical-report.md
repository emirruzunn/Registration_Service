# CampusHub Registration Service – Teknik Rapor ve Mimari Değerlendirme (Grup 4)

Bu doküman, Programlama Dilleri dersi dönem projesi **CampusHub** kapsamında Grup 4 tarafından geliştirilen **Registration Service** mikroservisinin teknik raporunu (Kapsam Madde 39), kullanılan yazılım mimarisi desenlerini, C# programlama dili değerlendirmesini (Kapsam Madde 36) ve 14 Aralık entegrasyon/güvenlik görevlerinin bulgularını içerir.

---

## 1. Kullanılan Dil, Framework ve Teknolojiler

| Bileşen | Seçilen Teknoloji | Kullanım Amacı |
|---|---|---|
| Programlama Dili | **C# 12 (.NET 8)** | Statik tipli, yüksek performanslı servis geliştirme |
| Web Framework | **ASP.NET Core 8 Web API** | RESTful HTTP uç noktaları, middleware ve DI (Dependency Injection) |
| Veri Erişimi (ORM) | **Entity Framework Core 8** | Veritabanı soyutlaması, transaction ve indeks yönetimi |
| Veritabanları | **PostgreSQL (Npgsql)** & **SQLite** | Bulut/ortak entegrasyonda PostgreSQL (`registration` şeması), lokalde SQLite |
| Kimlik Doğrulama | **JWT Bearer (`Microsoft.AspNetCore.Authentication.JwtBearer`)** | Gateway atlanarak gelen doğrudan isteklerde token ve yetki doğrulaması |
| API Sözleşmesi | **Swashbuckle (OpenAPI / Swagger)** | `/swagger` arayüzü ve otomatik `openapi.json` üretimi |
| Paketleme & Dağıtım | **Docker (Multi-stage)**, **GitHub Actions CI**, **Render** | Konteynerleştirme, otomatik test/build hattı ve bulut dağıtımı |
| Test Altyapısı | **xUnit** + `WebApplicationFactory` | Birim, entegrasyon, eşzamanlılık (concurrency) ve PostgreSQL testleri |

---

## 2. Yazılım Mimarisi Desenleri (Software Architecture Patterns)

Proje rastgele birbirine bağlanmış script'ler yerine, endüstride kabul görmüş **5 temel yazılım mimarisi deseni** üzerine inşa edilmiştir:

### 2.1. Mikroservis ve API Gateway Deseni (Tüm Sistem Mimarisi)

İstemci (tarayıcı) arka plandaki mikroservislerin adreslerini ayrı ayrı bilmez; tüm HTTP trafiği merkezi **API Gateway (Grup 1)** üzerinden geçer. Canlı veri akışı ise düşük gecikme için **WebSocket** protokolü üzerinden yürütülür.

```mermaid
flowchart TB
    subgraph Client["İstemci Katmanı"]
        UI["Web Tarayıcı (React + Vite)<br/>Grup 1"]
    end

    subgraph Edge["Giriş ve Yönlendirme Katmanı (API Gateway Pattern)"]
        GW["API Gateway (Node.js / Fastify :8000)<br/>Grup 1 · JWT Doğrulama & Yönlendirme"]
    end

    subgraph Services["Mikroservis Katmanı (Polyglot Microservices)"]
        AUTH["User / Auth Service (:8002)<br/>Grup 2 · Java / Spring Boot"]
        EVENT["Club / Event Service (:8003)<br/>Grup 3 · Python / FastAPI"]
        REG["Registration Service (:8004)<br/>Grup 4 · C# / ASP.NET Core"]
        AI["AI Inference Service (:8005)<br/>Grup 5 · Python / FastAPI (MDeBERTa)"]
        LIVE["Live Data Service (:8080)<br/>Grup 6 · Go / Gorilla WebSocket"]
    end

    subgraph Data["Veri Katmanı (Shared Server, Isolated Schemas)"]
        PG[("Ortak PostgreSQL Sunucusu (campushub)")]
        S_AUTH["Schema: auth<br/>(auth_svc)"]
        S_EVENT["Schema: event<br/>(event_svc)"]
        S_REG["Schema: registration<br/>(registration_svc)"]
        CSV[("1.3 GB Clickstream CSV<br/>(Streaming Okuma)")]
    end

    UI -->|"REST / JSON (Bearer JWT)"| GW
    UI <-->|"WebSocket (/ws)"| LIVE

    GW -->|"/api/auth/*"| AUTH
    GW -->|"/api/clubs, /api/events"| EVENT
    GW -->|"/api/registrations/*"| REG

    REG -->|"Senkron HTTP: GET /events/{id}<br/>(Retry + 4.5s Timeout Budget)"| EVENT
    EVENT -->|"Senkron HTTP: POST /ai/classify<br/>(5s Timeout, Fallback: OTHER)"| AI

    AUTH --> S_AUTH
    EVENT --> S_EVENT
    REG --> S_REG
    S_AUTH --- PG
    S_EVENT --- PG
    S_REG --- PG
    CSV --> LIVE
```

### 2.2. Katmanlı Mimari (Layered Architecture) ve Dependency Injection

Kapsam Madde 25–27 gereği `Program.cs` içerisinde hiçbir iş mantığı yer almaz; yalnızca bileşenlerin bağımlılık enjeksiyonu (DI) ile bağlanması yapılır:

```mermaid
flowchart LR
    REQ["HTTP İsteği"] --> MW["ErrorHandlingMiddleware<br/>(Ortak JSON Hata Formatı)"]
    MW --> AUTH_MW["JWT Bearer Kontrolü<br/>(Kimlik & Sahiplik)"]
    AUTH_MW --> CTRL["RegistrationsController<br/>(DTO Doğrulama & HTTP Kodları)"]
    CTRL --> SVC["RegistrationAppService<br/>(İş Kuralları & Kapasite)"]
    SVC --> CLIENT["HttpEventClient<br/>(Grup 3 API İletişimi)"]
    SVC --> REPO["RegistrationRepository<br/>(Transaction & Kilit)"]
    REPO --> DB[("EF Core DbContext<br/>PostgreSQL / SQLite")]
```

* **Controller Katmanı (`Controllers/`):** Yalnızca HTTP protokolüyle ilgilenir (`201`, `400`, `401`, `403`, `404`, `409`, `503`).
* **Service Katmanı (`Services/`):** İş kurallarını yürütür. `IRegistrationRepository` ve `IEventClient` arayüzlerine (interface) bağımlıdır; veritabanının SQLite mı PostgreSQL mi olduğunu bilmez.
* **Repository Katmanı (`Repositories/`):** Veritabanı sorgularını, transaction sınırlarını ve kilit mekanizmasını kapsüller.

### 2.3. Servis Başına Veritabanı / Şema Yalıtımı Deseni (Database-per-Service via Schema Isolation)

Projenin temel mimari kuralı (Kapsam Madde 6 ve 28) hiçbir mikroservisin başka bir mikroservisin tablosuna doğrudan SQL ile erişmemesidir. **14 Aralık Görev 1** kapsamında üç veritabanı tek bir PostgreSQL sunucusunda birleştirilirken bu kural **şema ve kullanıcı izolasyonu** ile korunmuştur:

* Tek PostgreSQL veritabanı (`campushub`) altında `auth`, `event` ve `registration` olmak üzere 3 ayrı şema açılır.
* Her servis kendi veritabanı rolüyle (`auth_svc`, `event_svc`, `registration_svc`) bağlanır ve yalnızca kendi şemasında yetkiye sahiptir.
* Örneğin Registration Service, bir etkinliğin varlığını kontrol etmek için `SELECT * FROM event.events` çalıştıramaz (`permission denied` alır); bunun yerine Grup 3'e `GET /events/{id}` HTTP isteği atmak zorundadır.

### 2.4. Dayanıklılık Desenleri: Retry, Timeout Budget ve Eşzamanlılık Kilidi

* **Retry + Toplam Süre Bütçesi (Timeout Budget):** `HttpEventClient`, Grup 3 servisinde geçici ağ hatası veya `5xx` oluştuğunda 100 ms ve 200 ms bekleyerek en fazla **3 deneme** yapar (`404` veya bozuk JSON gibi kalıcı hatalarda boşuna tekrar denemez). Tüm denemelerin toplam süresi **4,5 saniye** ile sınırlandırılmıştır ki Gateway'in 5 saniyelik zaman aşımı dolmadan kullanıcıya anlamlı `503 EVENT_SERVICE_UNAVAILABLE` yanıtı dönebilsin.
* **Kilit Dışı HTTP Çağrısı + Etkinlik Bazlı Kilit (`pg_advisory_xact_lock`):** Grup 3'e yapılan HTTP çağrısı veritabanı transaction'ının **dışında** tutulur (ağ yavaşken veritabanı kilitlenmez). Kontenjan sayımı ve kayıt ekleme adımları ise tek bir transaction içinde, PostgreSQL'de `pg_advisory_xact_lock(eventId)` (SQLite'ta `BEGIN IMMEDIATE`) ile korunur. Son 1 kişilik kontenjana aynı anda 10 istek gelse bile tam olarak 1 kişi kaydedilir, diğer 9 istek `409 EVENT_FULL` alır.

---

## 3. 14 Aralık Görevleri: Entegrasyon ve Güvenlik Denetimi Özeti

### Görev 1 – Veritabanı Birleştirme (Grup 2, Grup 3, Grup 4)
* Ortak PostgreSQL üzerinde `auth` (Grup 2), `event` (Grup 3) ve `registration` (Grup 4) şema yapısı kuruldu.
* Servisimizde `DatabaseSetup.cs` hem Render'ın `postgres://` bağlantı adresini otomatik `Npgsql` formatına çevirir hem de ortak veritabanında başka grupların tabloları mevcutken `EnsureCreated()` metodunun sessizce tablo oluşturmayı atlaması sorununu şema bazlı tablo kontrolüyle çözer.
* *Tespit edilen entegrasyon eksiği:* Grup 3'ün `requirements.txt` dosyasında `psycopg2-binary` sürücüsü eksik olduğu ve SQLAlchemy `postgres://` önekini kabul etmediği (`postgresql://` gerektiği) tespit edilip ilgili ekibe bildirildi.

### Görev 2 – Grup 1 İçin UI/UX İyileştirme Önerileri
* Hata kodlarının (`ALREADY_REGISTERED`, `EVENT_FULL`, `EVENT_SERVICE_UNAVAILABLE`) ham JSON yerine anlaşılır Türkçe kullanıcı bildirimlerine çevrilmesi.
* Etkinlik kartlarında kalan kontenjan göstergesi ve kontenjan dolduğunda "Kayıt Ol" butonunun pasifleşmesi.
* Kayıt iptal (`DELETE`) işleminden önce yanlış tıklamaları önleyen onay penceresi.
* Render'da uyuyan servislerin ilk uyanışında (cold start) yükleniyor iskeleti (skeleton/spinner) gösterilmesi.

### Görev 3 – Grup 2 (Auth Service) Kimlik Doğrulama ve Token Analizi
* **Şifre Saklama:** Kullanıcı parolaları veritabanında açık metin (plain-text) değil, **BCrypt** (`$2a$...`) ile tek yönlü hashlenmiş olarak güvenli biçimde saklanmaktadır.
* **Token Üretim Mekanizması:** Stateless **JWT** kullanılmaktadır. Kullanıcı **her giriş yaptığında (`POST /auth/login`)** 24 saat (`86400000 ms`) geçerli yeni bir token üretilir; **her HTTP isteğinde yeni token üretilmez**, aynı token süresi dolana kadar tekrar kullanılır. Refresh token veya sunucu taraflı token iptal (logout/blacklist) mekanizması bulunmamaktadır.
* **JWT İçeriği:** JWT şifreli (encrypted) değil **imzalıdır (signed)**; payload içindeki `sub` (e-posta), `userId`, `role` ve `name` alanları Base64 ile okunabilir ancak gizli anahtar olmadan değiştirilemez.
* **Tespit Edilen Güvenlik Bulguları:**
  1. *Kritik – Açık Varsayılan Gizli Anahtar:* `application.properties` ve `docker-compose.yml` içinde varsayılan `JWT_SECRET` açıkça yer almaktadır; üretim ortamında farklı bir `JWT_SECRET` tanımlanmazsa dışarıdan geçerli imza üretilebilir.
  2. *Kritik – Kayıtta Rol Yükseltme (Privilege Escalation):* `POST /auth/register` gövdesinde `"role": "SYSTEM_ADMIN"` gönderildiğinde kabul edilmektedir; kayıt uç noktasında rol her zaman `STUDENT` olarak sabitlenmelidir.
  3. *Orta – Algoritma Uyuşmazlığı Riski:* JJWT kütüphanesi HMAC algoritmasını anahtar uzunluğuna göre otomatik seçmektedir (varsayılan anahtarla `HS384`), ancak Gateway varsayılan olarak `HS512` beklemektedir. Ortak `JWT_SECRET` en az **64 byte (karakter)** olmalıdır.
  4. *Yüksek – Doğrudan Profil Sorgulama:* `GET /users/{id}` uç noktası token istemediği için ardışık ID taramasıyla kullanıcı e-posta ve rolleri okunabilmektedir.

### Görev 4 – Grup 6 (Live Data Service) Güvenlik ve Token Denetimi
* **Şifrelere Erişim:** Grup 6 servisinin ortak veritabanına veya Auth servisine **hiçbir bağlantısı yoktur**; kullanıcı şifrelerine erişemez. WebSocket üzerinden yayınlanan mesajlar yalnızca sentetik akış verisi (`userId`, `eventId`, `action`) içerir; parola, e-posta veya token ifşası yoktur.
* **Token ve Güvenlik Bulguları:**
  1. *Yüksek – Eşzamanlılık Çökmesi (Concurrency Race Condition):* Go kodunda bağlı WebSocket istemcilerini tutan `map` yapısı `sync.Mutex` ile kilitlenmemiştir. Aynı anda çok sayıda bağlantı açılıp kapandığında servis `fatal error: concurrent map writes` hatasıyla çökmektedir.
  2. *Orta – Kimliksiz ve CORS Açık WebSocket:* `/ws` uç noktası token doğrulaması yapmamakta ve `CheckOrigin` her kaynağı (`true`) kabul etmektedir.
  3. *Orta – Akış Kontrol Uç Noktaları:* Gateway'in yönlendirdiği `/stream/start` ve `/stream/stop` uç noktaları serviste tanımlı olmadığı için `404` dönmektedir.

### Görev 5 – Mikroservis Entegrasyonu ve Kendi Servisimizde Kapattığımız Açık
* Bulutta (Render) her mikroservisin kendi genel HTTPS adresi olduğu için, bir saldırganın API Gateway'i atlayıp doğrudan Registration Service'e istek atması riskine karşı servisimize de opsiyonel **JWT doğrulama ve sahiplik kontrolü** eklendi (`JWT_SECRET` tanımlıysa başkasının adına kayıt açma veya başkasının kaydını silme `403 FORBIDDEN`, tokensız istek `401 UNAUTHORIZED` döner).

---

## 4. Karşılaşılan Dağıtık Sistem Problemleri ve Çözümleri

1. **Bağımlı Servisin Kapalı veya Yavaş Olması (Grup 3 Cold Start / Kesinti):** Render ücretsiz planında servisler 15 dakika hareketsizlikten sonra uykuya geçtiği için ilk istekte 30–50 saniye gecikme yaşanabildi; lokalde ise Grup 3 hazır olmadan test yapabilmek için Nginx tabanlı `mock-event-service` kuruldu ve `HttpEventClient` içine geçici hatalar için retry + timeout mekanizması eklendi.
2. **Ortak PostgreSQL'de EF Core `EnsureCreated()` Tuzağı:** EF Core'un `EnsureCreated()` metodu veritabanında *herhangi bir* tablo gördüğünde (örneğin Grup 2'nin `users` tablosu) kendi tablosunu oluşturmayı atlamaktadır. Bu sorun `information_schema.tables` üzerinden doğrudan `registration.Registrations` tablosunu kontrol eden özel başlatıcı (`DatabaseSetup.Initialize`) ile çözüldü.
3. **Yarış Durumu (Race Condition) ve Kapasite Aşımı:** Son 1 kontenjan kaldığında aynı anda gelen iki istekten ikisinin de kapasiteyi uygun görüp kayıt açması problemi, SQLite'ta `BEGIN IMMEDIATE` transaction'ı ve PostgreSQL'de etkinlik bazlı `pg_advisory_xact_lock` kilidiyle çözüldü ve `EsZamanliKayitTests` ile doğrulandı.

---

## 5. Programlama Dili Değerlendirmesi: C# (Kapsam Madde 36)

### 1. Kullandığımız dilin (C#) güçlü yönleri nelerdir?
* **Derleme Zamanı Tip Güvenliği (Static Type Safety):** DTO'lar, servis arayüzleri ve veritabanı modelleri derleme anında kontrol edildiği için tip uyuşmazlığı hataları kod çalışmadan yakalandı.
* **Zengin Framework Ekosistemi (ASP.NET Core & EF Core):** Dependency Injection, JWT doğrulama, Swagger üretimi, `IHttpClientFactory` ve veritabanı işlemleri ek dış araçlara gerek kalmadan yerleşik ve standart bir yapıda sunuldu.
* **Birinci Sınıf Asenkron Programlama (`async` / `await`):** Grup 3'e HTTP isteği atarken veya PostgreSQL sorgusu beklerken thread'ler bloklanmadan yüksek eşzamanlılık sağlandı.

### 2. C# dilinin zayıf yönleri nelerdir?
* Küçük bir mikroservis için Python/FastAPI'ye kıyasla başlangıç dosya ve katman sayısı (boilerplate: `Controller`, `Interface`, `Service`, `Repository`, `DbContext`, `DTO`) daha fazladır.
* Docker imajı boyutu ve derleme süresi, Go'nun tek statik binary çıktısına göre daha büyüktür (bu nedenle iki aşamalı `sdk` -> `aspnet` Dockerfile kullanılmıştır).

### 3. Diğer grupların kullandığı dillerle C# arasındaki temel farklar nelerdir?
| Kriter | **C# / ASP.NET Core (Grup 4)** | **Java / Spring Boot (Grup 2)** | **Python / FastAPI (Grup 3 & 5)** | **Go (Grup 6)** | **TypeScript / Fastify (Grup 1)** |
|---|---|---|---|---|---|
| **Tip Sistemi** | Statik, güçlü, derlemeli | Statik, güçlü, derlemeli | Dinamik (type hint'ler çalışma anında Pydantic ile kontrol edilir) | Statik, derlemeli, minimalist | Statik (JS'e derlenir, çalışma anında silinir) |
| **Eşzamanlılık** | `Task` tabanlı `async/await` + Thread Pool | Thread / Virtual Thread | Event loop (`asyncio`), CPU işlerinde GIL sınırı | Çok hafif `goroutine` + `channel` | Tek thread Event Loop (`Promise` / `async-await`) |
| **En Uygun Alan** | Kurumsal API, karmaşık iş kuralları ve veri bütünlüğü | Kurumsal backend, güvenlik ekosistemleri | Hızlı prototipleme ve **Yapay Zeka (AI/ML)** | Yüksek yoğunluklu ağ/WebSocket akışı | Web arayüzü ve hafif API Gateway |

### 4. Static typing (statik tipleme) projemizi nasıl etkiledi?
Grup 3'ten dönen JSON cevabını `EventInfo(int Id, string? Title, int? Capacity)` kaydına (record) bağladığımızda hangi alanın zorunlu, hangisinin opsiyonel olduğu derleyici tarafından zorunlu tutuldu. Kod büyüdükçe (PostgreSQL ve JWT eklendiğinde) yapılan değişikliklerin eski kodu bozup bozmadığı derleme anında saniyeler içinde görüldü.

### 5. Dilimizde hata yönetimi nasıl gerçekleştiriliyor?
C#'ta hata yönetimi `try / catch` ve özel `Exception` sınıflarıyla (`NotFoundException` → 404, `ConflictException` → 409, `ServiceUnavailableException` → 503) gerçekleştirilir. İş katmanı HTTP detaylarını bilmeden anlamlı exception fırlatır; merkezi `ErrorHandlingMiddleware` tüm hataları yakalayıp kapsamdaki ortak `{ "error": "...", "message": "..." }` JSON formatına dönüştürür ve servisin beklenmeyen hatalarda çökmesini önler.

### 6. Null değerler nasıl ele alınıyor?
Projede `<Nullable>enable</Nullable>` (Nullable Reference Types) açıktır. Derleyici `string` ile `string?` (null olabilir) tiplerini birbirinden ayırır; olası `NullReferenceException` risklerini derleme uyarısı olarak gösterir. `??` (null-coalescing), `?.` ve pattern matching (`if (ev.Capacity is int capacity)`) ile null kontrolleri güvenli biçimde yapılmıştır.

### 7. Dependency ve package yönetimi nasıl yapılıyor?
Paket yönetimi **NuGet** üzerinden, `RegistrationService.csproj` dosyasındaki `<PackageReference>` tanımlarıyla bildirimsel olarak yapılır (`Npgsql.EntityFrameworkCore.PostgreSQL`, `Swashbuckle.AspNetCore`, `xunit`). `dotnet restore` komutu bağımlılıkları kilitli sürümleriyle indirir. Uygulama içi bileşen bağımlılıkları ise ASP.NET Core'un yerleşik **IoC / Dependency Injection** konteyneri (`AddScoped`, `AddSingleton`, `AddHttpClient`) ile yönetilir.

### 8. Concurrency (eşzamanlılık) nasıl destekleniyor?
ASP.NET Core her HTTP isteğini bloklamayan `async / await` (`Task<T>`) modeli ve `CancellationToken` desteğiyle işler. Veritabanı düzeyindeki eşzamanlı yarış durumları (aynı etkinliğe aynı anda gelen kayıt istekleri) ise transaction izolasyonu ve `pg_advisory_xact_lock` ile güvenli şekilde sıraya sokulmuştur.

### 9. Aynı servisi farklı bir dille yazmak isteseydik hangi dili seçerdik?
**Go** veya **Java (Spring Boot)** seçerdik:
* **Go:** Ağ çağrıları (`Registration -> Event Service`), düşük bellek tüketimi, çok hızlı konteyner açılış süresi (Render cold-start süresini saniyelere indirmesi) ve tek binary dağıtım kolaylığı nedeniyle mikroservisler arası iletişimde çok avantajlıdır.
* **Java / Spring Boot:** C#'a çok yakın katmanlı mimari, statik tip güvenliği ve JPA/Hibernate transaction desteği sunduğu için veri bütünlüğü gerektiren kayıt servisine doğal bir alternatiftir. (Öte yandan Grup 5'teki gibi bir yapay zeka servisi yazıyor olsaydık Hugging Face/PyTorch ekosistemi nedeniyle kesinlikle **Python** seçerdik.)
