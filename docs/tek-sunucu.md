# Bütün CampusHub'ı tek sunucuya kurma

6 grubun servisi ve ortak PostgreSQL tek bir Ubuntu sunucusunda, tek HTTPS adresi altında çalışır.
Her grubun kodu kendi GitHub reposunun `main` branch'inden derlenir.

```
internet ──443──> Caddy ─┬─ /api, /docs, /health ─> Gateway ─> Auth, Club/Event, Registration, Live Data
                         ├─ /ws ─────────────────> Live Data
                         └─ diğer ───────────────> Web arayüzü
```

Servislerin kendi portları internete kapalıdır; sadece sunucunun içinden erişilir.

## 1. Sunucuyu açın

- Ubuntu 24.04 LTS (x64), en az 2 CPU, 4 GB RAM, 30 GB disk
- Giriş yöntemi: SSH anahtarı
- Dışarıya açık portlar: **22** (mümkünse sadece kendi IP'nize), **80**, **443**
- Sunucuya yönlenen bir alan adı (Azure'da sanal makinenin "DNS name" ayarı yeterli)

## 2. Docker'ı kurun (sunucuda, bir kez)

[Docker'ın Ubuntu adımlarını](https://docs.docker.com/engine/install/ubuntu/) izleyin. Docker Compose 2.24.4
veya üstü gerekir (`docker compose version`). Sonra:

```bash
sudo usermod -aG docker $USER     # çıkıp tekrar bağlanın
```

4 GB RAM'de derleme sırasında bellek yetmesi için takas alanı açın:

```bash
sudo fallocate -l 4G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

## 3. Sistemi kurun

```bash
git clone https://github.com/emirruzunn/Registration_Service.git
cd Registration_Service/integration
./sunucu.sh kur ALAN_ADINIZ       # https:// yazmadan
./sunucu.sh ornek                 # örnek kulüp ve etkinlikler
```

Bu dosyalar `main`'e birleşmeden kurulum yapılacaksa klonladıktan sonra `git switch oguz/tek-sunucu` çalıştırın.

Şifreler ve `JWT_SECRET` ilk kurulumda rastgele üretilir, sunucudaki `integration/.env` dosyasında durur.
Bu dosyayı paylaşmayın.

## Sunucu yoksa: GitHub Codespaces

Demo için ücretsiz ve geçici bir seçenek. Codespace boşta kalınca durur; kalıcı bir sunucu değildir.

1. Repoda **Code → Codespaces** ile bu branch'ten bir codespace açın.
2. Terminalde: `cd integration && ./sunucu.sh kur && ./sunucu.sh ornek`
3. **Ports** sekmesinde 80 numaralı portun görünürlüğünü **Public** yapın.

Codespace durup yeniden açıldığında `./sunucu.sh kur` komutunu tekrar çalıştırın; veriler korunur.

## Günlük kullanım

| Komut | Ne yapar |
|---|---|
| `./sunucu.sh durum` | Servislerin durumu |
| `./sunucu.sh log gateway` | Bir servisin son logları (`auth-service`, `club-event-service`, `registration-service`, `ai-service`, `live-data-service`, `frontend`, `caddy`) |
| `./sunucu.sh kur` | Grupların `main`'indeki yeni kodu alıp günceller; veriler korunur |
| `./sunucu.sh test` | Uçtan uca test. Test kullanıcıları bırakır; demodan önce `sifirla` ve `ornek` çalıştırın |
| `./sunucu.sh sifirla` | Veritabanını **siler**, sistemi boş başlatır |

## Bilinen eksikler

- **Grup 2:** kayıt isteğindeki `role` alanı kabul ediliyor; herkes kendini `SYSTEM_ADMIN` yapabilir.
  Düzeltme Auth Service kodunda yapılmalı. O zamana kadar gerçek kişisel bilgi girmeyin.
- **AI** varsayılan olarak `fake` modda. Gerçek model için `.env`'de `AI_CLASSIFIER_BACKEND=real` yapıp
  `./sunucu.sh kur` çalıştırın; daha fazla bellek ister.
