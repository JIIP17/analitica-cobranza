# Cargador de la base HT (bd_historico) · Cartera_A · ANALISIS-015. Se construye en la PC de Analista (docker compose); no se sube a ningún registro.
# Las credenciales no van en la imagen: entran al correr (variables de entorno y el .env del modelo montado de solo lectura).
FROM python:3.11.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=America/Lima

RUN apt-get update \
    && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY cargador/ ./cargador/
RUN useradd --create-home --uid 1000 ht \
    && mkdir -p /salidas \
    && chown ht /salidas
USER ht

ENTRYPOINT ["python", "-B", "-m", "cargador"]
