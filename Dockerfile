FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --create-home closeloop \
    && install -d -o closeloop -g closeloop /var/lib/closeloop
WORKDIR /app
COPY app.py ./
COPY closeloop ./closeloop
COPY web ./web
COPY sandbox_apps ./sandbox_apps
ENV PYTHONDONTWRITEBYTECODE=1 CLOSELOOP_DB=/var/lib/closeloop/closeloop.db
USER closeloop
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=2)"
CMD ["python", "app.py", "--host", "0.0.0.0"]
