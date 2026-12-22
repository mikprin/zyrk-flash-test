FROM python:3.13-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app app
RUN useradd -u 10001 app && mkdir /data && chown app /data
USER app
ENV DATA_DIR=/data PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --start-period=10s --start-interval=1s CMD ["python","-c","import urllib.request as u;u.urlopen('http://127.0.0.1:8000/healthz',timeout=3)"]
# access-log выключен намеренно: секретный ключ отчёта передаётся в query string
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000","--no-access-log","--proxy-headers","--forwarded-allow-ips","*"]
