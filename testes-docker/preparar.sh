#!/bin/sh
# Certificado do site de mentira e pastas dos programas. Tudo em tmp/, apagado a cada rodada.
set -eu
cd "$(dirname "$0")"
mkdir -p tmp/torrents
chmod 777 tmp/torrents
cd tmp
openssl req -x509 -newkey rsa:2048 -nodes -days 5 -keyout ca.key -out ca.crt -subj '/CN=CA de teste' 2>/dev/null
openssl req -newkey rsa:2048 -nodes -keyout site.key -out site.csr -subj '/CN=site-teste.example' 2>/dev/null
printf 'subjectAltName=DNS:site-teste.example\nbasicConstraints=CA:FALSE\n' > ext
openssl x509 -req -in site.csr -CA ca.crt -CAkey ca.key -CAcreateserial -days 5 -out site.crt -extfile ext 2>/dev/null
cat /etc/ssl/certs/ca-certificates.crt ca.crt > ca-junto.crt
chmod 644 ./*.key ./*.crt
cat > ../../.env <<F
PUID=1234
PGID=1234
ESCUTAR=0.0.0.0
TORRENTS=$PWD/torrents
QBITTORRENT_CONFIG=$PWD/qbittorrent
PROWLARR_CONFIG=$PWD/prowlarr
F
