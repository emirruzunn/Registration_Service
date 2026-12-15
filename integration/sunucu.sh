#!/usr/bin/env bash
# Butun CampusHub'i tek sunucuda yonetir. Rehber: ../docs/tek-sunucu.md
#
#   ./sunucu.sh kur [alan-adi]   ilk kurulum ve guncelleme (Codespaces'te alan adi yazilmaz)
#   ./sunucu.sh ornek            ornek kulup ve etkinlik ekler
#   ./sunucu.sh test             uctan uca test (test verisi birakir, sonra: sifirla)
#   ./sunucu.sh durum            servislerin durumu
#   ./sunucu.sh log [servis]     son loglar
#   ./sunucu.sh sifirla          veritabanini SILER ve sistemi bos baslatir
set -euo pipefail
cd "$(dirname "$0")"

dc() { docker compose -f docker-compose.yml -f docker-compose.server.yml "$@"; }
hata() { echo "HATA: $*" >&2; exit 1; }
env_oku() { sed -n "s/^$1=//p" .env | head -1; }

env_hazirla() {
  local domain="$1"
  if [ ! -f .env ]; then
    [ -n "$domain" ] || hata "Ilk kurulumda alan adini yazin: ./sunucu.sh kur ornek.com"
    (
      umask 077
      {
        echo "DB_ADMIN_PASSWORD=$(openssl rand -hex 24)"
        echo "AUTH_DB_PASSWORD=$(openssl rand -hex 24)"
        echo "EVENT_DB_PASSWORD=$(openssl rand -hex 24)"
        echo "REGISTRATION_DB_PASSWORD=$(openssl rand -hex 24)"
        echo "JWT_SECRET=$(openssl rand -hex 48)"
        echo "AI_CLASSIFIER_BACKEND=fake"
        echo "DOMAIN=$domain"
      } > .env
    )
    echo "Rastgele sifrelerle .env olusturuldu (GitHub'a gonderilmez)."
  elif [ -n "$domain" ]; then
    sed -i '/^DOMAIN=/d' .env
    echo "DOMAIN=$domain" >> .env
  fi
  [ -n "$(env_oku DOMAIN)" ] || hata ".env icinde DOMAIN yok: ./sunucu.sh kur ornek.com"
}

kur() {
  local domain="${1:-}" site=""
  if [ "${CODESPACES:-}" = "true" ] && [ -z "$domain" ]; then
    # HTTPS'i GitHub saglar; Caddy container icinde duz HTTP dinler
    domain="${CODESPACE_NAME}-80.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-app.github.dev}"
    site=":80"
  fi
  case "$domain" in
    */*|*:*|*" "*) hata "Alan adini https:// ve / olmadan yazin, or. ornek.com" ;;
  esac
  env_hazirla "$domain"
  # Diger komutlar da ayni ayari kullansin diye .env'de durur
  sed -i '/^SITE=/d' .env
  [ -z "$site" ] || echo "SITE=$site" >> .env
  # Bellek yetsin diye servisler sirayla derlenir. --pull yok: Docker Hub limitine takilmasin.
  for s in auth-service ai-service club-event-service registration-service live-data-service gateway frontend; do
    echo "== Derleniyor: $s"
    dc build "$s"
  done
  dc up -d --wait --wait-timeout 300 || { dc ps -a; hata "Bazi servisler acilmadi. Bakmak icin: ./sunucu.sh log"; }
  echo
  echo "Hazir: https://$(env_oku DOMAIN)   (Swagger: https://$(env_oku DOMAIN)/docs)"
}

case "${1:-}" in
  kur)     kur "${2:-}" ;;
  ornek)   python3 ornek_veri.py ;;
  test)
    python3 -c 'import websockets' 2>/dev/null || hata "Once kurun: sudo apt install -y python3-websockets"
    set -a; . ./.env; set +a
    python3 smoke_test.py
    echo "Not: test kullanicilari veritabaninda kaldi. Temizlemek icin: ./sunucu.sh sifirla"
    ;;
  durum)   dc ps -a ;;
  log)     shift; dc logs --tail 100 "$@" ;;
  sifirla)
    read -r -p "Butun kullanicilar, etkinlikler ve kayitlar silinecek. Devam icin EVET yazin: " cevap
    [ "$cevap" = "EVET" ] || hata "Iptal edildi."
    dc down
    docker volume rm campushub_campushub-db-data
    dc up -d --wait --wait-timeout 300
    ;;
  *) sed -n '4,9p' "$(basename "$0")"; exit 1 ;;
esac
