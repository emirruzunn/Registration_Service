# CampusHub Entegrasyonu – Bütün Servisler Tek Sistemde

Bu klasör 6 grubun servisini **ortak bir PostgreSQL** ile tek komutla ayağa kaldırır (Görev 1 ve 5).
Her grubun kodu **kendi GitHub reposunun `main` branch'inden** derlenir; kimsenin kodu kopyalanmaz.

| Servis | Grup | Port | Kaynak |
|---|---|---|---|
| Web arayüzü | 1 | 3000 | `sarpyuksel/campushub-web-gateway` (`frontend/`) |
| API Gateway | 1 | 8000 | `sarpyuksel/campushub-web-gateway` (`gateway/`) |
| Auth | 2 | 8002 | `campushub-Authentication-Service/campushub-auth-service` |
| Club / Event | 3 | 8003 | `zeynep-baskurt/campushub-club-event-service` (+ PostgreSQL sürücüsü) |
| Registration | 4 | 8004 | bu repo |
| AI | 5 | 8005 | `kaderterik/campushub-ai-service` |
| Live Data | 6 | 8080 | `Ikbalbegumer/campushub-live-data-service` |
| Ortak PostgreSQL | 2, 3, 4 | – (dışarı açık değil) | `postgres:16-alpine` + `db/init/01-schemas.sh` |

## Çalıştırma

Docker Desktop açıkken:

```bash
cd integration
cp .env.example .env            # şifreleri ve JWT_SECRET'ı doldurun (JWT_SECRET en az 64 karakter)
docker compose up -d --build    # ilk derleme 10-15 dk sürebilir
pip install websockets
python3 smoke_test.py           # uçtan uca test + güvenlik kontrolleri
```

- Web arayüzü: http://localhost:3000
- Gateway Swagger: http://localhost:8000/docs
- Durdurmak: `docker compose down` (veritabanını da silmek için `docker compose down -v`)

GitHub'da da çalışır: **Actions → "Entegrasyon (tum servisler)" → Run workflow**. Rapor, çalışmanın
`entegrasyon-raporu` artifact'ında (`smoke-report.txt`).

## Ortak veritabanı (Görev 1)

```
campushub (tek PostgreSQL veritabanı)
 ├─ schema auth          sahibi auth_svc          Grup 2: users
 ├─ schema event         sahibi event_svc         Grup 3: clubs, events, event_categories, ...
 └─ schema registration  sahibi registration_svc  Grup 4: Registrations
```

- Her servis **kendi kullanıcısıyla** bağlanır ve **sadece kendi schema'sını** görür. Başka bir servisin
  tablosunu okumaya çalışırsa PostgreSQL `permission denied` döner (test bunu kontrol eder).
  Böylece veriler tek merkezde birleşir ama kapsamın 6. maddesi ("başka servisin veritabanına doğrudan
  erişmez") korunur.
- Kullanıcıların `search_path`'i kendi schema'sına ayarlı olduğu için servis kodlarında schema belirtmeye
  gerek yok: Grup 2 ve Grup 3 tablolarını otomatik olarak kendi schema'larında oluşturur.
- Şifreler `.env`'den gelir, repoya yazılmaz.

### Grupların yapması gereken değişiklikler

| Grup | Değişiklik | Neden |
|---|---|---|
| 3 | `requirements.txt`'e `psycopg2-binary` ekleyin | Şu an PostgreSQL'e bağlanamıyor (`No module named 'psycopg2'`). Burada geçici olarak `club-event-service/Dockerfile` ekliyor. |
| 3 | `DATABASE_URL` `postgres://` ile başlıyorsa `postgresql://` yapın | Render `postgres://` verir, SQLAlchemy 2 bunu kabul etmez. |
| 2 | Değişiklik gerekmez | `SPRING_DATASOURCE_URL/USERNAME/PASSWORD` ortam değişkenleri yeterli. |
| 4 | Değişiklik gerekmez | `DATABASE_URL` + `DB_SCHEMA=registration`. |

## Tek sunucuda internete açmak

Bütün sistem HTTPS ile tek sunucuya kurulabilir: [../docs/tek-sunucu.md](../docs/tek-sunucu.md)

## Bulut (Render) için

Aynı yapı Render'daki ortak PostgreSQL'de de kurulabilir: veritabanını açan kişi `db/init/01-schemas.sh`
içindeki SQL'i bir kez çalıştırır (şifreleri değiştirerek) ve her gruba **sadece kendi kullanıcısının**
bağlantı adresini özelden gönderir. Ayrıntı: [../docs/deploy.md](../docs/deploy.md).

## Zaman aşımları

Registration Service, Event Service'i en fazla `EVENT_SERVICE_TOTAL_TIMEOUT_SECONDS` (varsayılan 4,5 sn)
bekler. Gateway'in `REQUEST_TIMEOUT_MS` değeri bundan büyük olmalı; burada 10 sn. Render'da uyuyan
servisler 30-50 sn'de uyandığı için orada Registration'da 45 sn, Gateway'de 60000 ms önerilir.
