
FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p /app/data /app/logs

EXPOSE 8000

# JWT_SECRET_KEY is intentionally not baked into the image.
# Provide it at runtime (must be at least 32 bytes):
#
#   docker run -e JWT_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')" \
#       -p 8000:8000 novastore-api

CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
