# Grup 3 (Club / Event Service) icin GECICI entegrasyon katmani.
#
# Grup 3'un kodu GitHub'dan oldugu gibi alinir ("upstream" build context'i, bkz. docker-compose.yml).
# Tek fark: ortak PostgreSQL'e baglanabilmesi icin psycopg2 surucusu eklenir.
# Grup 3 requirements.txt'ye "psycopg2-binary" ekleyince bu dosya silinip compose'da
# dogrudan onlarin repo adresi kullanilabilir.
FROM python:3.11-slim
WORKDIR /app

COPY --from=upstream requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt psycopg2-binary==2.9.10

COPY --from=upstream app ./app

EXPOSE 8003
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8003"]
