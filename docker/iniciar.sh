#!/bin/sh
# Começa como root só para acertar o dono da pasta de dados. Todo o resto roda com PUID e PGID.
set -eu
PUID=${PUID:-1000} PGID=${PGID:-1000}

if [ "$(id -u)" = 0 ]; then
  if [ "$PUID" = 0 ]; then
    echo 'Tracker Watch: PUID=0 não é aceito. Use o mesmo PUID do qBittorrent.' >&2
    exit 1
  fi
  if [ "$(stat -c %u:%g /config)" != "$PUID:$PGID" ]; then chown -R "$PUID:$PGID" /config; fi
  exec setpriv --reuid="$PUID" --regid="$PGID" --clear-groups --no-new-privs tini -g -- "$0"
fi

if ! [ -w /config ]; then
  echo "Tracker Watch: não consigo gravar em /config com o usuário $(id -u):$(id -g)." >&2
  exit 1
fi

# Casa temporária: nada pessoal fica fora de /config.
HOME=$(mktemp -d /tmp/casa.XXXXXX)
export HOME XDG_RUNTIME_DIR="$HOME" DISPLAY=:99 NO_AT_BRIDGE=1 GSETTINGS_BACKEND=memory

# O isolamento extra do WebKit precisa de permissões que o Docker costuma negar.
if [ -z "${TRACKERWATCH_SANDBOX:-}" ]; then
  if bwrap --unshare-all --ro-bind / / --proc /proc --dev /dev true 2>/dev/null; then
    TRACKERWATCH_SANDBOX=1
  else
    TRACKERWATCH_SANDBOX=0
    echo 'Tracker Watch: o Docker não permite o isolamento extra do navegador. Vale só o do contêiner (veja o README).'
  fi
fi
export TRACKERWATCH_SANDBOX

# Se uma peça da janela de login cair, ela volta sozinha.
manter() {
  while true; do "$@" >/dev/null 2>&1 || true; sleep 2; done
}
manter Xtigervnc "$DISPLAY" -geometry 1140x860 -depth 24 -localhost -SecurityTypes None -rfbport 5900 -nolisten tcp &
manter openbox &
manter websockify 127.0.0.1:6080 127.0.0.1:5900 &

exec python3 /app/server.py
