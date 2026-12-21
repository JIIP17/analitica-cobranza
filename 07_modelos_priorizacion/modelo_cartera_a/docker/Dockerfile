# Imagen del modelo de recaudo de Cartera_A (cartera 57) · ANALISIS-010
# Se construye en la PC de Analista con correr_modelo_cartera_a.ps1 -Reconstruir; no se sube a ningún registro externo.
# Las credenciales NO van en la imagen: entran al correr, con --env-file.
FROM python:3.11.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=America/Lima

RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 tzdata \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY cartera_a/ ./cartera_a/
COPY pruebas/ ./pruebas/
RUN useradd --create-home --uid 1000 cartera_a \
    && mkdir -p /salidas /modelo \
    && chown cartera_a /salidas
USER cartera_a

# La huella del código va al final: si fuera arriba, cada cambio de código obligaría a reinstalar todas las librerías
ARG CODIGO_SHA=sin_dato
LABEL org.empresa.app="cartera_a-modelo" \
      org.empresa.codigo_sha="${CODIGO_SHA}"

ENTRYPOINT ["python", "-B", "-m", "cartera_a.main"]
