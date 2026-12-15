#!/usr/bin/env python3
"""CampusHub uctan uca entegrasyon testi + guvenlik kontrolleri.

Kullanim (docker compose up'tan sonra):
    pip install websockets
    python3 smoke_test.py

Bolumler:
  A. Saglik kontrolleri          (Gorev 5: butun servisler ayakta mi)
  B. Uctan uca akis (Gateway)    (Gorev 5: kayit -> giris -> kulup -> etkinlik -> etkinlige kayit)
  C. Ortak veritabani            (Gorev 1: tek PostgreSQL, schema'lar, servisler arasi yalitim)
  D. Grup 2 token analizi        (Gorev 3)
  E. Grup 6 guvenlik denetimi    (Gorev 4)

Fonksiyonel kontroller (A, B, C) basarisiz olursa cikis kodu 1 olur.
Guvenlik bulgulari (D, E) "BULGU" olarak raporlanir, cikis kodunu etkilemez.
"""
import asyncio
import base64
import hashlib
import hmac
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

GATEWAY = os.getenv("GATEWAY_URL", "http://localhost:8000")
AUTH = os.getenv("AUTH_URL", "http://localhost:8002")
EVENT = os.getenv("EVENT_URL", "http://localhost:8003")
REGISTRATION = os.getenv("REGISTRATION_URL", "http://localhost:8004")
AI = os.getenv("AI_URL", "http://localhost:8005")
LIVE = os.getenv("LIVE_URL", "http://localhost:8080")
LIVE_WS = LIVE.replace("http", "ws", 1) + "/ws"
DB_CONTAINER = os.getenv("DB_CONTAINER", "campushub-db")
# Grup 2'nin GitHub'daki application.properties ve docker-compose.yml dosyalarinda acikca yazan anahtar
AUTH_PUBLIC_DEFAULT_SECRET = "CampusHubSuperSecretKeyForJwtAuthentication2026MustBeLongEnough"

failures = []
findings = []
RUN = str(int(time.time()))


# ------------------------------------------------------------------ yardimcilar
def http(method, url, body=None, token=None, headers=None, timeout=20):
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json"} if body is not None else {}
    if token:
        h["Authorization"] = f"Bearer {token}"
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode(errors="replace")
            return r.status, _json(raw), raw, dict(r.headers)
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        return e.code, _json(raw), raw, dict(e.headers)
    except Exception as e:  # baglanti hatasi, timeout
        return 0, None, str(e), {}


def _json(raw):
    try:
        return json.loads(raw)
    except Exception:
        return None


def check(name, ok, detail=""):
    print(f"  {'OK  ' if ok else 'HATA'}  {name}" + (f"  ({detail})" if detail and not ok else ""))
    if not ok:
        failures.append(f"{name}: {detail}")
    return ok


def finding(severity, text):
    print(f"  BULGU [{severity}]  {text}")
    findings.append((severity, text))


def info(text):
    print(f"  bilgi  {text}")


def b64url_decode(part):
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def jwt_parts(token):
    h, p, _ = token.split(".")
    return json.loads(b64url_decode(h)), json.loads(b64url_decode(p))


def forge_jwt(secret, claims, alg="HS512"):
    digest = {"HS256": hashlib.sha256, "HS384": hashlib.sha384, "HS512": hashlib.sha512}[alg]
    header = b64url(json.dumps({"alg": alg, "typ": "JWT"}).encode())
    payload = b64url(json.dumps(claims).encode())
    sig = hmac.new(secret.encode(), f"{header}.{payload}".encode(), digest).digest()
    return f"{header}.{payload}.{b64url(sig)}"


def wait_healthy(name, url, seconds=240):
    deadline = time.time() + seconds
    status = 0
    while time.time() < deadline:
        status, _, _, _ = http("GET", url, timeout=5)
        if status == 200:
            return True
        time.sleep(3)
    return False


def new_user(label, role=None, password="Test12345!"):
    email = f"{label}.{RUN}@campushub.test"
    body = {"name": f"Test {label}", "email": email, "password": password}
    if role:
        body["role"] = role
    s, j, raw, _ = http("POST", f"{GATEWAY}/api/auth/register", body)
    s2, j2, raw2, _ = http("POST", f"{GATEWAY}/api/auth/login", {"email": email, "password": password})
    token = (j2 or {}).get("token")
    return s, s2, token, (j2 or {}).get("userId"), email


def container_restarts(name):
    if not shutil.which("docker"):
        return None
    r = subprocess.run(["docker", "inspect", "-f", "{{.RestartCount}}", name], capture_output=True, text=True)
    return int(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip().isdigit() else None


def container_logs(name):
    if not shutil.which("docker"):
        return ""
    r = subprocess.run(["docker", "logs", name], capture_output=True, text=True)
    return r.stdout + r.stderr


def psql(user, password, sql):
    """Ortak veritabaninda, verilen kullaniciyla SQL calistirir (docker exec)."""
    cmd = ["docker", "exec", "-e", f"PGPASSWORD={password}", DB_CONTAINER,
           "psql", "-h", "127.0.0.1", "-U", user, "-d", "campushub", "-At", "-c", sql]
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()


# ------------------------------------------------------------------ A
def section_health():
    print("\nA. Saglik kontrolleri (Gorev 5)")
    services = [
        ("Gateway (G1)", f"{GATEWAY}/health"),
        ("Auth (G2)", f"{AUTH}/health"),
        ("Club/Event (G3)", f"{EVENT}/health"),
        ("Registration (G4)", f"{REGISTRATION}/health"),
        ("AI (G5)", f"{AI}/health"),
        ("Live Data (G6)", f"{LIVE}/health"),
    ]
    for name, url in services:
        check(f"{name} ayakta: {url}", wait_healthy(name, url), "240 sn icinde 200 donmedi")
    s, j, raw, _ = http("GET", f"{EVENT}/health/dependencies")
    info(f"Club/Event bagimliliklari: {raw[:200]}")


# ------------------------------------------------------------------ B
def section_flow():
    print("\nB. Uctan uca akis: Gateway -> Auth / Club-Event / AI / Registration (Gorev 5)")
    s_reg, s_login, token_a, user_a, email_a = new_user("ogrenci-a")
    check("Kullanici kaydi  POST /api/auth/register -> 201", s_reg == 201, f"gelen {s_reg}")
    check("Giris  POST /api/auth/login -> 200 + token", s_login == 200 and bool(token_a), f"gelen {s_login}")
    if not token_a:
        return None

    s, j, raw, _ = http("GET", f"{GATEWAY}/api/auth/me", token=token_a)
    check("Gateway, Auth'un token'ini kabul ediyor  GET /api/auth/me -> 200", s == 200,
          f"gelen {s} {raw[:120]} (JWT_SECRET / JWT_ALGORITHM uyumsuz olabilir)")

    s, j, raw, _ = http("POST", f"{GATEWAY}/api/clubs",
                        {"name": f"Bowling Kulubu {RUN}", "description": "Entegrasyon testi"}, token_a)
    check("Kulup olustur  POST /api/clubs -> 201", s == 201, f"gelen {s} {raw[:120]}")
    club_id = (j or {}).get("id")

    s, j, raw, _ = http("POST", f"{GATEWAY}/api/events", {
        "clubId": club_id, "title": "Bowling Turnuvasi",
        "description": "Kampus bowling turnuvasi, herkes davetli.",
        "startTime": "2026-12-20T18:00:00", "capacity": 1}, token_a, timeout=30)
    check("Etkinlik olustur (AI kategori atar)  POST /api/events -> 201", s == 201, f"gelen {s} {raw[:160]}")
    event_id = (j or {}).get("id")
    info(f"Etkinlik {event_id}: kategoriler={(j or {}).get('categories')} (AI Service'ten)")

    s, j, raw, _ = http("GET", f"{GATEWAY}/api/events/{event_id}")
    check("Etkinlik detayi  GET /api/events/{id} -> 200", s == 200, f"gelen {s}")

    s, j, raw, _ = http("POST", f"{GATEWAY}/api/registrations", {"eventId": event_id}, token_a)
    ok = s == 201 and (j or {}).get("status") == "REGISTERED" and (j or {}).get("userId") == user_a
    check("Etkinlige kayit  POST /api/registrations -> 201 REGISTERED (userId token'dan)", ok,
          f"gelen {s} {raw[:160]}")
    reg_id = (j or {}).get("registrationId")

    s, j, raw, _ = http("POST", f"{GATEWAY}/api/registrations", {"eventId": event_id}, token_a)
    check("Ayni etkinlige ikinci kayit -> 409 ALREADY_REGISTERED",
          s == 409 and (j or {}).get("error") == "ALREADY_REGISTERED", f"gelen {s} {raw[:120]}")

    _, _, token_b, user_b, _ = new_user("ogrenci-b")
    s, j, raw, _ = http("POST", f"{GATEWAY}/api/registrations", {"eventId": event_id}, token_b)
    check("Kontenjan dolu (capacity 1) -> 409 EVENT_FULL",
          s == 409 and (j or {}).get("error") == "EVENT_FULL", f"gelen {s} {raw[:120]}")

    s, j, raw, _ = http("GET", f"{GATEWAY}/api/registrations/me", token=token_a)
    check("Kayitlarim  GET /api/registrations/me -> 200, etkinlik listede",
          s == 200 and any(r.get("eventId") == event_id for r in (j or [])), f"gelen {s} {raw[:120]}")

    s, j, raw, _ = http("DELETE", f"{GATEWAY}/api/registrations/{reg_id}", token=token_b)
    check("Baskasinin kaydini iptal -> 403", s == 403, f"gelen {s}")

    s, j, raw, _ = http("DELETE", f"{GATEWAY}/api/registrations/{reg_id}", token=token_a)
    check("Kaydi iptal  DELETE /api/registrations/{id} -> 200 CANCELLED",
          s == 200 and (j or {}).get("status") == "CANCELLED", f"gelen {s} {raw[:120]}")

    s, j, raw, _ = http("POST", f"{GATEWAY}/api/registrations", {"eventId": event_id}, token_b)
    check("Iptalden sonra yer acildi, ikinci ogrenci kayit olur -> 201", s == 201, f"gelen {s} {raw[:120]}")

    s, j, raw, _ = http("POST", f"{GATEWAY}/api/registrations", {"eventId": 99999999}, token_a)
    check("Olmayan etkinlige kayit -> 404 EVENT_NOT_FOUND (Registration -> Event Service)",
          s == 404 and (j or {}).get("error") == "EVENT_NOT_FOUND", f"gelen {s} {raw[:120]}")

    s, j, raw, _ = http("POST", f"{GATEWAY}/api/registrations", {"eventId": event_id})
    check("Token olmadan kayit -> 401", s == 401, f"gelen {s}")

    # Gateway'i atlayip Registration Service'e dogrudan gitmek (Render'da adres herkese acik)
    s, j, raw, _ = http("POST", f"{REGISTRATION}/registrations", {"userId": user_b, "eventId": event_id})
    check("Gateway atlanarak dogrudan Registration'a tokensiz istek -> 401", s == 401, f"gelen {s} {raw[:100]}")
    s, j, raw, _ = http("POST", f"{REGISTRATION}/registrations", {"userId": user_b, "eventId": event_id}, token_a)
    check("Dogrudan Registration'a baskasi adina kayit -> 403", s == 403, f"gelen {s} {raw[:100]}")
    s, j, raw, _ = http("POST", f"{EVENT}/events", {"clubId": club_id, "title": "Gateway'siz etkinlik",
                        "startTime": "2026-12-21T10:00:00", "capacity": 5})
    if s == 201:
        finding("yuksek", "Club/Event Service'e Gateway atlanarak tokensiz etkinlik eklenebiliyor "
                          "(POST /events, POST /clubs kimlik kontrolu yapmiyor).")

    return {"token_a": token_a, "user_a": user_a, "user_b": user_b, "email_a": email_a}


# ------------------------------------------------------------------ C
def section_database():
    print("\nC. Ortak veritabani (Gorev 1)")
    if not shutil.which("docker"):
        info("docker yok, veritabani kontrolleri atlandi")
        return
    admin_pw = os.getenv("DB_ADMIN_PASSWORD", "")
    rc, out = psql("campushub_admin", admin_pw,
                   "SELECT schemaname || '.' || tablename || ' (' || tableowner || ')' FROM pg_tables "
                   "WHERE schemaname IN ('auth','event','registration') ORDER BY 1")
    tables = out.splitlines() if rc == 0 else []
    for t in tables:
        info(f"tablo: {t}")
    check("Grup 2 tablosu auth schema'sinda (auth.users)", any(t.startswith("auth.users") for t in tables), out[:200])
    check("Grup 3 tablolari event schema'sinda (event.events)", any(t.startswith("event.events") for t in tables), out[:200])
    check("Grup 4 tablosu registration schema'sinda (registration.Registrations)",
          any(t.startswith("registration.Registrations") for t in tables), out[:200])

    rc, out = psql("registration_svc", os.getenv("REGISTRATION_DB_PASSWORD", ""), "SELECT count(*) FROM auth.users")
    check("Yalitim: Registration kullanicisi auth.users'i OKUYAMAZ", rc != 0 and "permission denied" in out, out[:120])
    rc, out = psql("event_svc", os.getenv("EVENT_DB_PASSWORD", ""), 'SELECT count(*) FROM registration."Registrations"')
    check("Yalitim: Event kullanicisi registration tablosunu OKUYAMAZ", rc != 0 and "permission denied" in out, out[:120])
    rc, out = psql("auth_svc", os.getenv("AUTH_DB_PASSWORD", ""), "SELECT count(*) FROM event.events")
    check("Yalitim: Auth kullanicisi event.events'i OKUYAMAZ", rc != 0 and "permission denied" in out, out[:120])

    rc, out = psql("campushub_admin", admin_pw, "SELECT left(password, 7) FROM auth.users LIMIT 1")
    check("Sifreler veritabaninda BCrypt hash olarak duruyor ($2a$...)", rc == 0 and out.startswith("$2"), out[:60])

    rc, out = psql("campushub_admin", admin_pw, "SELECT count(*) FROM event.event_registrations")
    if rc == 0:
        info(f"event.event_registrations (Grup 3'te kullanilmayan kayit tablosu): {out} satir")


# ------------------------------------------------------------------ D
def section_auth_security(ctx):
    print("\nD. Grup 2 kimlik dogrulama ve token analizi (Gorev 3)")
    email = f"token-analiz.{RUN}@campushub.test"
    http("POST", f"{AUTH}/auth/register", {"name": "Token Analiz", "email": email, "password": "Test12345!"})
    tokens = []
    for _ in range(2):
        s, j, raw, _ = http("POST", f"{AUTH}/auth/login", {"email": email, "password": "Test12345!"})
        tokens.append((j or {}).get("token"))
        time.sleep(1.2)
    if not all(tokens):
        check("Auth login token donuyor", False, "token alinamadi")
        return

    header, payload = jwt_parts(tokens[0])
    info(f"Token basligi: {header}")
    info(f"Token icerigi (sadece base64, sifreli degil): {payload}")
    life_h = (payload.get("exp", 0) - payload.get("iat", 0)) / 3600
    info(f"Token omru: {life_h:.0f} saat; her giriste yeni token: {tokens[0] != tokens[1]}; "
         f"her istekte yeni token: hayir (ayni token istek basina tekrar kullaniliyor)")
    finding("bilgi", f"Token imzali ({header.get('alg')}) ama sifreli degil: e-posta, ad, rol ve userId "
                     "token'i goren herkes tarafindan okunabilir.")
    finding("orta", f"Refresh token / cikis (logout) / iptal yok: calinan token {life_h:.0f} saat gecerli kalir.")

    # Varsayilan (GitHub'da acik) anahtarla sahte SYSTEM_ADMIN token'i
    forged = forge_jwt(AUTH_PUBLIC_DEFAULT_SECRET, {
        "sub": "saldirgan@x.com", "userId": 1, "role": "SYSTEM_ADMIN", "name": "Sahte",
        "iat": int(time.time()), "exp": int(time.time()) + 3600}, alg="HS384")
    s, _, _, _ = http("GET", f"{GATEWAY}/api/registrations?userId=1", token=forged)
    check("GitHub'daki varsayilan anahtarla uretilen sahte token bu kurulumda REDDEDILIYOR", s == 401, f"gelen {s}")
    finding("kritik", "Grup 2'nin JWT anahtari application.properties ve docker-compose.yml'de acikca duruyor. "
                      "Sunucu JWT_SECRET verilmeden ya da bu degerle calisirsa herkes SYSTEM_ADMIN token'i uretebilir.")

    # Kayit sirasinda rol secilebiliyor mu?
    s_reg, s_login, token_admin, admin_id, _ = new_user("rol-yukseltme", role="SYSTEM_ADMIN")
    role = None
    if token_admin:
        role = jwt_parts(token_admin)[1].get("role")
    if role == "SYSTEM_ADMIN":
        s, j, raw, _ = http("GET", f"{GATEWAY}/api/registrations?userId={ctx['user_a'] if ctx else 1}", token=token_admin)
        finding("kritik", "POST /auth/register govdesindeki \"role\" alani kabul ediliyor: herkes kendini "
                          f"SYSTEM_ADMIN yapabiliyor (bu hesapla baska kullanicinin kayitlari okundu: HTTP {s}).")
    else:
        info(f"Kayitta rol secme engellenmis (rol: {role})")

    s, j, raw, _ = http("GET", f"{AUTH}/users/1")
    if s == 200 and "email" in raw:
        finding("yuksek", "Auth'ta GET /users/{id} token istemiyor: Auth'un adresini bilen herkes id sirasiyla "
                          "butun kullanicilarin e-posta ve rollerini toplayabilir.")
    s, _, _, _ = http("POST", f"{AUTH}/auth/register",
                      {"name": "Zayif", "email": f"zayif.{RUN}@campushub.test", "password": "1234"})
    if s == 201:
        finding("orta", "4 karakterlik sifre ('1234') kabul ediliyor.")
    codes = [http("POST", f"{AUTH}/auth/login", {"email": email, "password": f"yanlis{i}"})[0] for i in range(8)]
    if all(c == 401 for c in codes):
        finding("orta", "Giris denemelerinde sinir yok: 8 yanlis sifre denemesinin hepsi 401, engelleme yok.")


# ------------------------------------------------------------------ E
async def ws_receive(url, origin=None, timeout=10):
    import websockets
    kwargs = {"additional_headers": {"Origin": origin}} if origin else {}
    async with websockets.connect(url, open_timeout=timeout, **kwargs) as ws:
        return await asyncio.wait_for(ws.recv(), timeout)


async def ws_churn(url, rounds=6, per_round=60):
    """Ayni anda cok sayida baglanti acip kapatir (istemci listesinin kilitsiz kullanimi)."""
    import websockets

    async def one():
        try:
            async with websockets.connect(url, open_timeout=5) as ws:
                await asyncio.sleep(0.05)
        except Exception:
            pass

    for _ in range(rounds):
        await asyncio.gather(*(one() for _ in range(per_round)))


def section_live_data(token):
    print("\nE. Grup 6 Live Data guvenlik denetimi (Gorev 4)")
    s, j, raw, h = http("GET", f"{LIVE}/health")
    info(f"/health cevabi: {s} {raw[:80]!r} (Content-Type: {h.get('Content-Type')})")
    if j is None:
        finding("dusuk", "Live Data /health ortak JSON formatinda degil (kapsam madde 24: service/status/version).")

    try:
        import websockets  # noqa: F401
    except ImportError:
        info("websockets paketi yok (pip install websockets); WebSocket kontrolleri atlandi")
        return

    try:
        msg = asyncio.run(ws_receive(LIVE_WS, origin="https://kotu-niyetli-site.example"))
        check("Live Data WebSocket yayini calisiyor (/ws)", True)
        info(f"Ornek mesaj: {msg[:160]}")
        finding("orta", "/ws baglantisi token istemiyor ve her Origin'i kabul ediyor (CheckOrigin: true): "
                        "herhangi bir site canli akisa baglanabilir.")
        if any(k in msg.lower() for k in ("password", "sifre", "token", "email")):
            finding("yuksek", "WebSocket mesajlarinda sifre/token/e-posta alani var.")
        else:
            info("Yayinlanan mesajlarda sifre, token veya e-posta yok (sadece sentetik userId/eventId/action).")
    except Exception as e:
        check("Live Data WebSocket yayini calisiyor (/ws)", False, str(e)[:160])

    s, j, raw, _ = http("POST", f"{GATEWAY}/api/stream/start", {"rate": 50}, token)
    info(f"Gateway POST /api/stream/start -> {s} {raw[:100]}")
    s_direct, _, raw_direct, _ = http("POST", f"{LIVE}/stream/start", {"rate": 50})
    if s_direct == 404:
        finding("orta", f"Live Data'da /stream/start ve /stream/stop yok (dogrudan: 404 {raw_direct.strip()!r}); "
                        f"Gateway bunu kullaniciya HTTP {s} olarak donuyor. Web arayuzundeki baslat/durdur dugmeleri calismiyor.")
    info("Gateway, Authorization basligini (kullanici token'i) Live Data'ya da iletiyor; Live Data token'i "
         "kullanmiyor ve loglamiyor. Sifrelere erisimi yok: veritabani ya da Auth baglantisi bulunmuyor.")

    restarts_before = container_restarts("live-data-container")
    asyncio.run(ws_churn(LIVE_WS))
    time.sleep(3)
    restarts_after = container_restarts("live-data-container")
    crashed = restarts_after is not None and restarts_before is not None and restarts_after > restarts_before
    logs = container_logs("live-data-container")
    if crashed or "concurrent map" in logs:
        finding("yuksek", "Ayni anda cok sayida WebSocket baglantisi acilip kapaninca Live Data coktu "
                          "('fatal error: concurrent map writes', container yeniden baslatildi: "
                          f"{restarts_before} -> {restarts_after}). Istemci map'i kilitsiz.")
    else:
        s, _, _, _ = http("GET", f"{LIVE}/health", timeout=5)
        info(f"Baglanti stres testinden sonra Live Data /health -> {s}; cokme gorulmedi (kilitsiz map yine de risk).")


# ------------------------------------------------------------------ main
def main():
    print(f"CampusHub entegrasyon testi  (gateway: {GATEWAY})")
    section_health()
    ctx = section_flow()
    section_database()
    section_auth_security(ctx)
    section_live_data(ctx["token_a"] if ctx else None)

    print("\n================ OZET ================")
    print(f"Fonksiyonel hata: {len(failures)}")
    for f in failures:
        print(f"  - {f}")
    print(f"Guvenlik bulgusu: {len(findings)}")
    for sev, text in findings:
        print(f"  - [{sev}] {text}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
