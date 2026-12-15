#!/usr/bin/env python3
"""Demo icin ornek kulup ve etkinlik ekler (Gateway uzerinden). Kulup varsa hicbir sey yapmaz."""
import json
import os
import secrets
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta

GATEWAY = os.getenv("GATEWAY_URL", "http://127.0.0.1:8000")

ORNEKLER = [
    ("Yazılım Kulübü", "Yazılım ve teknoloji etkinlikleri", [
        ("Yapay Zekâya Giriş Atölyesi", "Python ile makine öğrenmesine giriş.", 7, 40),
        ("Hackathon", "24 saatlik takım yarışması.", 14, 60),
    ]),
    ("Müzik Kulübü", "Konserler ve müzik atölyeleri", [
        ("Akustik Konser", "Öğrenci gruplarından açık hava konseri.", 10, 100),
    ]),
    ("Spor Kulübü", "Turnuvalar ve antrenmanlar", [
        ("Bowling Turnuvası", "Kampüs bowling turnuvası, herkes davetli.", 12, 2),
    ]),
]


def istek(method, path, body=None, token=None):
    headers = {"Content-Type": "application/json"} if body is not None else {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(GATEWAY + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        sys.exit(f"HATA: {method} {path} -> {e.code} {e.read().decode(errors='replace')[:200]}")
    except urllib.error.URLError as e:
        sys.exit(f"HATA: Gateway'e ulasilamadi ({GATEWAY}): {e.reason}")


def main():
    if istek("GET", "/api/clubs"):
        print("Zaten kulup var, ornek veri eklenmedi.")
        return

    # Kulup/etkinlik eklemek giris istiyor. Sifre rastgele ve saklanmaz: bu hesaba sonra girilmez.
    email = f"ornek-veri-{secrets.token_hex(4)}@campushub.test"
    sifre = secrets.token_urlsafe(24)
    istek("POST", "/api/auth/register",
          {"name": "Ornek Veri", "email": email, "password": sifre, "role": "STUDENT"})
    token = istek("POST", "/api/auth/login", {"email": email, "password": sifre})["token"]

    bugun = datetime.now().replace(hour=18, minute=0, second=0, microsecond=0)
    for ad, aciklama, etkinlikler in ORNEKLER:
        kulup = istek("POST", "/api/clubs", {"name": ad, "description": aciklama}, token)
        for baslik, detay, gun, kapasite in etkinlikler:
            e = istek("POST", "/api/events", {
                "clubId": kulup["id"], "title": baslik, "description": detay,
                "startTime": (bugun + timedelta(days=gun)).isoformat(), "capacity": kapasite}, token)
            print(f"Etkinlik {e['id']}: {baslik} (kapasite {kapasite}, kategoriler {e.get('categories')})")


if __name__ == "__main__":
    main()
