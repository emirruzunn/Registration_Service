#!/bin/bash
# Ortak PostgreSQL: Grup 2 (auth), Grup 3 (event) ve Grup 4 (registration) tek sunucuda.
#
# Her servis kendi kullanicisiyla baglanir ve SADECE kendi schema'sina erisebilir.
# Boylece veritabanlari tek merkezde birlesir ama kapsam madde 6 korunur:
# hicbir servis baska bir servisin tablosunu dogrudan okuyamaz.
#
#   auth          -> auth_svc          (Grup 2, tablo: users)
#   event         -> event_svc         (Grup 3, tablolar: clubs, events, ...)
#   registration  -> registration_svc  (Grup 4, tablo: Registrations)
#
# postgres imaji bu dosyayi veritabani ILK olusturulurken bir kez calistirir
# (/docker-entrypoint-initdb.d). Sifreler ortam degiskenlerinden gelir, repoya yazilmaz.
set -euo pipefail

: "${AUTH_DB_PASSWORD:?AUTH_DB_PASSWORD tanimli degil}"
: "${EVENT_DB_PASSWORD:?EVENT_DB_PASSWORD tanimli degil}"
: "${REGISTRATION_DB_PASSWORD:?REGISTRATION_DB_PASSWORD tanimli degil}"

psql -v ON_ERROR_STOP=1 \
     --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
     -v db="$POSTGRES_DB" \
     -v auth_pw="$AUTH_DB_PASSWORD" \
     -v event_pw="$EVENT_DB_PASSWORD" \
     -v registration_pw="$REGISTRATION_DB_PASSWORD" <<'SQL'
-- Varsayilan olarak herkes her veritabanina baglanabilir ve public schema'yi kullanabilir: kapat
REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
REVOKE ALL ON DATABASE postgres FROM PUBLIC;
REVOKE ALL ON SCHEMA public FROM PUBLIC;

CREATE ROLE auth_svc         LOGIN PASSWORD :'auth_pw';
CREATE ROLE event_svc        LOGIN PASSWORD :'event_pw';
CREATE ROLE registration_svc LOGIN PASSWORD :'registration_pw';

-- Baglanabilsinler. CREATE: servislerin acilista calistirdigi
-- "CREATE SCHEMA IF NOT EXISTS" komutu icin gerekli (schema zaten var, yenisi olusmaz).
GRANT CONNECT, CREATE ON DATABASE :"db" TO auth_svc, event_svc, registration_svc;

-- Her schema'nin sahibi kendi servisi; digerlerinin USAGE yetkisi yok
CREATE SCHEMA auth         AUTHORIZATION auth_svc;
CREATE SCHEMA event        AUTHORIZATION event_svc;
CREATE SCHEMA registration AUTHORIZATION registration_svc;

-- Servis kodunda schema belirtmeye gerek kalmasin: tablolar kendi schema'sinda olusur
ALTER ROLE auth_svc         SET search_path = auth;
ALTER ROLE event_svc        SET search_path = event;
ALTER ROLE registration_svc SET search_path = registration;
SQL

echo "Ortak veritabani hazir: schema'lar auth, event, registration"
