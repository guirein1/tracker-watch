"""O que muda de um computador para outro. Tudo pode ser trocado por variáveis de ambiente (veja o README)."""
import os
from pathlib import Path

BASE = Path(os.environ.get('TRACKERWATCH_BASE', '/srv/media-stack'))           # pasta com config/radarr, config/sonarr, config/prowlarr e config/qbittorrent
NOME = os.environ.get('TRACKERWATCH_NOME', 'trackerwatch.lan')                 # endereço usado na rede, atrás de um proxy com senha
REGRAS = Path(os.environ.get('TRACKERWATCH_REGRAS', Path(__file__).resolve().parent / 'trackers.json'))
# Perfis de qualidade do Sonarr em que você prefere o áudio original. Exemplo: "10,11"
PERFIS_ORIGINAL = {int(n) for n in os.environ.get('TRACKERWATCH_PERFIS_ORIGINAL', '').split(',') if n.strip()}
