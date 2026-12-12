FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --create-home relay \
    && install -d -o relay -g relay /var/lib/relay
WORKDIR /app
COPY app.py ./
COPY relay ./relay
COPY web ./web
ENV PYTHONDONTWRITEBYTECODE=1 RELAY_DB=/var/lib/relay/relay.db
USER relay
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=2)"
CMD ["python", "app.py", "--host", "0.0.0.0"]
