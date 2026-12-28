"""Seeds: tempo de H&R que falta, retorno de disco e torrents parados.

As regras ficam em trackers.json. Só cuida do que JÁ está no qBittorrent.
Nunca apaga torrents nem arquivos."""
import hashlib, json, os, re, subprocess, time, urllib.error, urllib.parse
from pathlib import Path
import config as cfg
from resume import bdec

SEMEANDO = ('uploading', 'stalledUP', 'queuedUP', 'forcedUP', 'checkingUP')
BAIXANDO = ('downloading', 'stalledDL', 'queuedDL', 'forcedDL', 'metaDL', 'forcedMetaDL')
MODOS = ('observar', 'ligada', 'desligada')
AUTOMACOES = ('disco', 'reinicio', 'parados')


# ---------- regras de H&R
def regra(hosts, cfg):
    for h in hosts:
        for dom, r in cfg['trackers'].items():
            if h == dom or h.endswith('.' + dom):
                return r
    return cfg['padrao_privado']


def faltam(t, r, cfg):
    """Segundos de seed que ainda faltam. Zero quando já cumpriu."""
    semeou, subiu, baixou, tam = (float(t.get(k) or 0) for k in ('seeding_time', 'uploaded', 'downloaded', 'total_size'))
    proprio = r.get('upload_proprio_horas') and not baixou
    precisa = (float(r['upload_proprio_horas'] if proprio else r['min_seed_horas']) + float(cfg.get('margem_horas', 0))) * 3600
    if r.get('sem_hr') or semeou >= precisa:
        return 0
    if not proprio:
        pct = r.get('limiar_pct')
        if tam > 0 and pct is not None and baixou > 0 and (baixou * 100 < tam * pct or not r.get('inclui_limiar') and baixou * 100 == tam * pct):
            return 0
        if tam > 0 and not baixou and semeou > 0:
            return 0
        if r.get('ratio_alternativo') and baixou > 0 and subiu / baixou >= float(r['ratio_alternativo']):
            return 0
    return int(precisa - semeou)


def sem_historico(t):
    """Nada baixado, enviado nem semeado: em geral entrou para reaproveitar arquivos que já existiam.
    Pelos números não dá para afirmar H&R; só o aviso do próprio site prova a dívida."""
    return not any(float(t.get(k) or 0) for k in ('downloaded', 'uploaded', 'seeding_time'))


def confirmado(nome, avisos):
    """O site cita este torrent nos avisos de H&R?"""
    n = norma(Path(nome).stem if nome.lower().endswith(('.mkv', '.mp4', '.avi')) else nome)
    return len(n) > 12 and any(n in norma(a) for a in avisos)


def norma(s):
    return re.sub('[^a-z0-9]', '', s.lower())


def retomaveis(ts, devendo, pedidos, fora):
    """Torrents completos e parados que ainda devem seed ou têm pedido de reseed.
    `fora` traz os que o tracker excluiu: semear esses não adianta."""
    alvo = [norma(p) for p in pedidos]
    saida = []
    for t in ts:
        if t['state'] not in ('stoppedUP', 'pausedUP') or t['hash'] in fora:
            continue
        n = norma(Path(t['name']).stem)
        if t['hash'] in devendo or len(n) > 16 and any(n in p for p in alvo):
            saida.append(t['hash'])
    return saida


# ---------- disco
def uuid_esperado(volume, fstab='/etc/fstab'):
    try:
        for linha in Path(fstab).read_text().splitlines():
            c = linha.split()
            if len(c) > 1 and c[0].startswith('UUID=') and c[1] == volume:
                return c[0][5:]
    except OSError:
        pass
    return None


def disco_certo(volume, fstab='/etc/fstab'):
    """Montado e com o UUID do disco gravado em .qb-volume-id. Sem etiqueta não dá para ter certeza."""
    esperado = uuid_esperado(volume, fstab)
    try:
        return bool(esperado) and os.path.ismount(volume) and Path(volume, '.qb-volume-id').read_text().strip() == esperado
    except OSError:
        return False


def docker(*args, timeout=30):
    """O serviço pode não estar no grupo docker; nesse caso usa sg."""
    import shlex
    r = subprocess.run(['docker', *args], capture_output=True, text=True, timeout=timeout)
    if r.returncode and 'permission denied' in r.stderr.lower():
        r = subprocess.run(['sg', 'docker', '-c', shlex.join(['docker', *args])], capture_output=True, text=True, timeout=timeout)
    return r


def container_ve(volume):
    r = docker('exec', cfg.conexao('qbittorrent')['conteiner'], 'cat', volume + '/.qb-volume-id')
    return r.returncode == 0 and r.stdout.strip() == uuid_esperado(volume)


def completo(h, bt):
    """Todas as peças constam como baixadas. Na dúvida, False: retomar um incompleto faria o qBittorrent baixar."""
    try:
        r = bdec((bt / (h + '.fastresume')).read_bytes())[0]
        info = bdec((bt / (h + '.torrent')).read_bytes())[0][b'info']
        n, p = len(info[b'pieces']) // 20, r[b'pieces']
    except (OSError, KeyError, ValueError, IndexError):
        return False
    if not n:
        return False
    if len(p) == (n + 7) // 8 and n > 1:
        return sum(x.bit_count() for x in p) >= n
    return len(p) == n and all(x & 1 or x & 128 and n == 1 for x in p)


def arquivos_ok(q, t):
    fs = json.load(q('torrents/files?hash=' + t['hash']))
    for f in fs:
        p = Path(t['save_path']) / f['name']
        try:
            if f['priority'] and p.stat().st_size != f['size']:
                return False
        except OSError:
            return False
    return bool(fs)


def conteudo_certo(q, t, bt):
    """Fração das peças do torrent que batem com os arquivos do disco. Só lê: não passa pelo qBittorrent."""
    info = bdec((bt / (t['hash'] + '.torrent')).read_bytes())[0][b'info']
    tam, hashes = info[b'piece length'], info[b'pieces']
    fs = json.load(q('torrents/files?hash=' + t['hash']))
    esperados = [(f[b'length'], b'p' in f.get(b'attr', b'')) for f in info[b'files']] if b'files' in info else [(info[b'length'], False)]
    if [n for n, enche in esperados if not enche] != [f['size'] for f in fs]:
        raise ValueError('a lista de arquivos não bate com o torrent')
    nomes = iter(fs)
    peca, falta, total, certas = hashlib.sha1(), tam, 0, 0

    def fechar():
        nonlocal peca, falta, total, certas
        certas += peca.digest() == hashes[total * 20:total * 20 + 20]
        total += 1
        peca, falta = hashlib.sha1(), tam

    for n, enche in esperados:
        arq = None if enche else open(Path(t['save_path']) / next(nomes)['name'], 'rb')
        try:
            while n:
                pedido = min(n, falta, 1 << 20)
                b = arq.read(pedido) if arq else bytes(pedido)
                if len(b) != pedido:
                    raise ValueError('um arquivo tem tamanho diferente')
                peca.update(b)
                n -= pedido
                falta -= pedido
                if not falta:
                    fechar()
        finally:
            if arq:
                arq.close()
    if falta < tam:
        fechar()
    if total != len(hashes) // 20 or not total:
        raise ValueError('a lista de peças não bate com o torrent')
    return certas / total


# ---------- comandos no qBittorrent
def mandar(q, acao, hashes):
    corpo = urllib.parse.urlencode({'hashes': '|'.join(hashes)}).encode()
    try:
        q('torrents/' + acao, corpo).read()
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        # Nome dos comandos antes do qBittorrent 5.
        q('torrents/' + {'start': 'resume', 'stop': 'pause'}[acao], corpo).read()


def retomar(q, hashes, espera=60, passo=3):
    """Retoma e confere. Se algum começar a baixar, para na hora. Devolve (semeando, travados)."""
    alvo = set(hashes)
    if not alvo:
        return 0, 0
    mandar(q, 'start', sorted(alvo))
    fim = time.time() + espera
    parados = set()
    while True:
        time.sleep(passo)
        est = {t['hash']: t['state'] for t in json.load(q('torrents/info')) if t['hash'] in alvo}
        ruins = [h for h, e in est.items() if e in BAIXANDO and h not in parados]
        if ruins:
            mandar(q, 'stop', ruins)
            parados.update(ruins)
        bons = {h for h, e in est.items() if e in SEMEANDO} - parados
        if len(bons) + len(parados) >= len(alvo) or time.time() >= fim:
            return len(bons), len(alvo) - len(bons)


PARADO = ('stoppedDL', 'pausedDL', 'stoppedUP', 'pausedUP')


def conferir_e_semear(q, h, bt, limite=7200, passo=5):
    """Semeia só se 100% do conteúdo bater. Devolve (semeando, frase). Nunca deixa o torrent baixar."""
    um = lambda: next((t for t in json.load(q('torrents/info')) if t['hash'] == h), None)
    t = um()
    if not t or t['state'] not in PARADO or not sem_historico(t):
        return False, 'O torrent mudou desde a última leitura'
    try:
        if not arquivos_ok(q, t):
            return False, 'Arquivos ausentes ou com tamanho diferente'
        # Conferido aqui antes: num arquivo incompleto, o qBittorrent poderia mudar o nome dele.
        f = conteudo_certo(q, t, bt)
    except (OSError, ValueError, KeyError, IndexError) as e:
        return False, 'Não consegui conferir: ' + (str(e) if type(e) is ValueError else type(e).__name__)
    if f < 1:
        return False, f'{min(int(f * 1000) / 10, 99.9)}% dos arquivos conferem. Ficou parado, sem baixar nada'
    if not (t['progress'] >= 1 and not t['amount_left']):
        q('torrents/recheck', ('hashes=' + h).encode()).read()
        fim = time.time() + limite
        time.sleep(passo)
        while (t := um()) and (t['state'].startswith('checking') or t['state'] in PARADO and t['progress'] < 1 and time.time() < fim - limite + 6 * passo):
            if time.time() > fim:
                return False, 'A conferência do qBittorrent demorou demais'
            time.sleep(passo)
        if not t:
            return False, 'O torrent saiu do qBittorrent'
        if t['progress'] < 1 or t['amount_left']:
            if t['state'] not in PARADO:
                mandar(q, 'stop', [h])
            return False, 'O qBittorrent não reconheceu os arquivos como completos. Ficou parado'
    ok, _ = retomar(q, [h], passo=min(passo, 3))
    return (True, '100% conferido, semeando') if ok else (False, '100% conferido, mas o qBittorrent não começou a semear')


def retomar_disco(q, volume, bt):
    """Devolve (semeando, para conferir)."""
    ts = [t for t in json.load(q('torrents/info')) if t['state'] == 'missingFiles' and t['content_path'].startswith(volume + '/')]
    bons = [t['hash'] for t in ts if completo(t['hash'], bt) and arquivos_ok(q, t)]
    ok, travados = retomar(q, bons)
    return ok, travados + len(ts) - len(bons)


def reiniciar_qbit(qlist, espera=240):
    r = docker('restart', '-t', '120', cfg.conexao('qbittorrent')['conteiner'], timeout=180)
    if r.returncode:
        raise RuntimeError('docker: ' + r.stderr.strip()[:120])
    fim = time.time() + espera
    while time.time() < fim:
        time.sleep(4)
        try:
            q = qlist()
            if json.load(q('torrents/info')):
                return q
        except Exception:
            pass
    raise RuntimeError('o qBittorrent não voltou a responder')
