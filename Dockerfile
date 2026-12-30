FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/data
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libchromaprint-tools ffmpeg && rm -rf /var/lib/apt/lists/*
RUN groupadd --gid 10001 requestsapp && useradd --uid 10001 --gid 10001 --no-create-home requestsapp \
    && mkdir -p /data && touch /data/.initialized && chown -R 10001:10001 /data
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py v5.py v6.py v7.py art7.py v71.py v72.py v73.py v74.py v75.py v76.py v77.py v78.py v8.py v9.py v10.py v11.py v12auto.py v12listen.py v13.py v13listen.py v131.py v132.py v133.py v133lid.py release11.py fileops.py genre_rules.py ./
COPY static ./static
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz',timeout=3)"
CMD ["uvicorn","app:app","--host","0.0.0.0","--port","8080","--workers","1","--no-access-log","--no-proxy-headers"]
