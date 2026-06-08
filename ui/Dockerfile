FROM python:3.11-slim

WORKDIR /app

# Зависимости ставятся при сборке образа (а не в command compose) —
# чтобы корпоративный прокси подставлялся стандартно через
# `docker build --build-arg http_proxy=... --build-arg https_proxy=...`
# или переменные окружения демона Docker, без правок compose-файла.
RUN pip install --no-cache-dir streamlit==1.58.0 httpx==0.28.1

COPY ui.py .

ENV PYTHONUNBUFFERED=1

EXPOSE 8501

CMD ["streamlit", "run", "ui.py", \
     "--server.address=0.0.0.0", \
     "--server.port=8501", \
     "--server.baseUrlPath=/focus-groups-ui", \
     "--server.enableCORS=false", \
     "--server.enableXsrfProtection=false"]
