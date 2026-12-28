"""Senha do painel, sessões e a janela de login dentro do navegador.

A senha é guardada só como hash. A janela (noVNC) passa por aqui, então vale a mesma senha e não há outra porta aberta."""
import hashlib, hmac, http.cookies, json, os, re, secrets, select, socket, threading, time
from pathlib import Path

import config as cfg

DURA = 30 * 86400
NOVNC = Path(os.environ.get('TRACKERWATCH_NOVNC', '/usr/share/novnc'))
TEM_TELA = cfg.DOCKER and NOVNC.is_dir()
TELA = ('127.0.0.1', 6080)      # websockify, só dentro do contêiner
trava = threading.RLock()
erros = []


def _ler(nome):
    try:
        return json.loads((cfg.PASTA / nome).read_text())
    except (OSError, ValueError):
        return {}


def _hash(senha, sal):
    return hashlib.scrypt(senha.encode(), salt=bytes.fromhex(sal), n=2**14, r=8, p=1).hex()


def _definir(senha):
    sal = secrets.token_hex(16)
    cfg._gravar('acesso.json', dict(sal=sal, hash=_hash(senha, sal), sessoes={}))


def preparar():
    """Devolve a senha criada agora, ou None se já havia uma."""
    pedida = os.environ.get('TRACKERWATCH_SENHA', '')
    d = _ler('acesso.json')
    if pedida:
        if len(pedida) < 8:
            raise SystemExit('TRACKERWATCH_SENHA: use pelo menos 8 letras ou números.')
        if not d or not hmac.compare_digest(_hash(pedida, d['sal']), d['hash']):
            _definir(pedida)
        return None
    if d:
        return None
    nova = '-'.join(secrets.token_hex(2) for _ in range(4))
    _definir(nova)
    return nova


def _marca(ficha):
    return hashlib.sha256(ficha.encode()).hexdigest()


def entrar(senha):
    """Ficha da sessão, ou ValueError. Depois de 5 erros em 5 minutos, espera."""
    with trava:
        agora = time.time()
        erros[:] = [t for t in erros if agora - t < 300]
        if len(erros) >= 5:
            raise ValueError('Muitas tentativas. Espere alguns minutos.')
        d = _ler('acesso.json')
        if not d or not isinstance(senha, str) or len(senha) > 500 or not hmac.compare_digest(_hash(senha, d['sal']), d['hash']):
            erros.append(agora)
            raise ValueError('Senha incorreta.')
        erros.clear()
        ficha = secrets.token_urlsafe(32)
        d['sessoes'] = {k: v for k, v in d['sessoes'].items() if v > agora}
        d['sessoes'][_marca(ficha)] = int(agora + DURA)
        cfg._gravar('acesso.json', d)
        return ficha


def biscoito(ficha, https):
    return f'trackerwatch={ficha}; Path=/; HttpOnly; SameSite=Strict; Max-Age={DURA}' + ('; Secure' if https else '')


def dentro(cabecalho):
    try:
        c = http.cookies.SimpleCookie(cabecalho or '').get('trackerwatch')
    except http.cookies.CookieError:
        return False
    return bool(c) and _ler('acesso.json').get('sessoes', {}).get(_marca(c.value), 0) > time.time()


# ---------- janela de login
def novnc(caminho):
    """Só os módulos do visualizador, nunca outro arquivo."""
    m = re.fullmatch(r'/novnc/((?:core|vendor)/(?:[\w-]+/)*[\w-]+\.js)', caminho)
    p = NOVNC / m[1] if m else None
    return p.read_bytes() if p and p.is_file() else None


def tunel(h):
    """Liga o navegador à tela virtual. Quem chama já conferiu a senha e a origem."""
    chave, protocolo = h.headers.get('Sec-WebSocket-Key', ''), h.headers.get('Sec-WebSocket-Protocol', '')
    if not TEM_TELA or h.headers.get('Upgrade', '').lower() != 'websocket' or not re.fullmatch(r'[A-Za-z0-9+/=]{16,40}', chave) or re.search(r'[^\w ,.-]', protocolo):
        return h.reply({}, status=404)
    try:
        fim = socket.create_connection(TELA, timeout=5)
    except OSError:
        return h.reply({}, status=503)
    with fim:
        pedido = f'GET /websockify HTTP/1.1\r\nHost: 127.0.0.1:6080\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: {chave}\r\n'
        fim.sendall((pedido + (f'Sec-WebSocket-Protocol: {protocolo}\r\n' if protocolo else '') + '\r\n').encode())
        lados = {h.connection: fim, fim: h.connection}
        try:
            while True:
                prontos, _, _ = select.select(list(lados), [], [], 3600)
                if not prontos:
                    return
                for a in prontos:
                    b = a.recv(65536)
                    if not b:
                        return
                    lados[a].sendall(b)
        except OSError:
            return
