FROM python:3.11-slim

ARG APP_HOME=/app
WORKDIR ${APP_HOME}

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# --- NUEVO: dependencias ---
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# ---------------------------

# Copiamos la aplicación y el script de arranque
COPY app/ ./app/
COPY configs/ ./configs/
COPY docker/start.sh /app/start.sh
RUN chmod +x /app/start.sh

CMD ["/app/start.sh"]
