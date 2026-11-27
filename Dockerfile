FROM python:3.12-slim
WORKDIR /app
COPY requirements*.txt ./
ARG INSTALL_ML=false
ARG INSTALL_NEWS=false
ARG INSTALL_PRODUCTION=false
RUN if [ "$INSTALL_ML" = "true" ]; then pip install --no-cache-dir -r requirements-ml.txt; else pip install --no-cache-dir -r requirements-public.txt; fi && if [ "$INSTALL_NEWS" = "true" ]; then pip install --no-cache-dir -r requirements-news.txt; fi && if [ "$INSTALL_PRODUCTION" = "true" ]; then pip install --no-cache-dir -r requirements-production.txt; fi && useradd --create-home --uid 10001 compass && mkdir /app/data && chown compass:compass /app/data
COPY backend ./backend
COPY frontend ./frontend
COPY ml ./ml
USER compass
ENV DATA_DIR=/app/data PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["sh","-c","exec uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --no-access-log"]
