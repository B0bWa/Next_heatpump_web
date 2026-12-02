FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    NEXTHP_DATA=/data \
    TZ=Europe/Amsterdam

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY nexthp_web ./nexthp_web

VOLUME /data
EXPOSE 8099
HEALTHCHECK --interval=60s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8099/api/session')"
CMD ["python", "-m", "nexthp_web"]
