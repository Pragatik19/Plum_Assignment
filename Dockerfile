# Single-image deploy: build the React frontend, then run the FastAPI backend
# which serves both the API and the built frontend.

# ---- Stage 1: build the frontend ----
FROM node:20-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- Stage 2: backend runtime ----
FROM python:3.11-slim
WORKDIR /app/backend

# Install Python deps first (better layer caching).
COPY backend/pyproject.toml ./
RUN pip install --no-cache-dir . || true
COPY backend/ ./
RUN pip install --no-cache-dir .

# Place the built frontend where the app serves it from (REPO_ROOT/frontend/dist).
COPY --from=frontend /app/frontend/dist /app/frontend/dist

ENV PORT=8000
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
