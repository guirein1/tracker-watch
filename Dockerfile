FROM debian:trixie-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      bubblewrap ca-certificates fonts-dejavu-core gir1.2-gtk-3.0 gir1.2-webkit2-4.1 novnc openbox \
      python3 python3-gi python3-requests tigervnc-standalone-server tini tzdata websockify xdg-dbus-proxy \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY *.py *.js *.html style.css LICENSE ./
COPY docker/iniciar.sh /usr/local/bin/iniciar
RUN rm -f test*.py cenario_de_teste.py \
 && chmod 755 /usr/local/bin/iniciar \
 && mkdir -p /config /data /programas/config/prowlarr /programas/config/qbittorrent \
 && python3 -m compileall -q .

ENV TRACKERWATCH_DOCKER=1 \
    TRACKERWATCH_DADOS=/config \
    TRACKERWATCH_BASE=/programas \
    TRACKERWATCH_DISCOS=/data/ \
    TRACKERWATCH_ESCUTAR=0.0.0.0 \
    PYTHONUNBUFFERED=1

EXPOSE 8796
VOLUME /config
HEALTHCHECK --interval=60s --timeout=10s --start-period=30s \
  CMD ["python3", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8796/saude', timeout=8)"]
ENTRYPOINT ["/usr/local/bin/iniciar"]
