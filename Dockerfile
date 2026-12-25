# One container serves the website and the API from one address.

FROM node:22-slim AS frontend
WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
RUN useradd --create-home app
WORKDIR /srv/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
COPY --from=frontend /frontend/dist /srv/frontend/dist
RUN chown -R app:app /srv
USER app
# The model and the index are built into the image, so a restart on a host without
# permanent storage loses nothing. The build stops here if a PDF is missing.
RUN python -m app.ingest --strict
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
