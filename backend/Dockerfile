FROM python:3.12-slim

WORKDIR /app

COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt

COPY backend/ ./backend/
COPY db/ ./db/
COPY pipelines/ ./pipelines/
COPY scripts/ ./scripts/

EXPOSE 8000
