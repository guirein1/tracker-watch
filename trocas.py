"""O que fazer com torrents que o tracker removeu.

  Existe versão nova ou pacote que usa os mesmos arquivos -> juntar: liga os arquivos ao torrent novo e baixa só o resto.
  Não terminou de baixar e nada nele se aproveita         -> apagar, se ninguém mais usa os arquivos.
  Completo e sem versão nova                              -> soltar: sai do qBittorrent e os arquivos ficam.
                                                             A troca por outra versão, no futuro, é do Radarr e do Sonarr.

Reaproveitar usa hardlink, então o qBittorrent poderia escrever no arquivo original. Por isso todas as
peças internas de cada arquivo são conferidas por hash antes de o torrent novo entrar."""
import contextlib, hashlib, json, os, re, sqlite3, time, urllib.error, urllib.parse, uuid
from pathlib import Path
import config
from resume import bdec

PROWLARR = config.BASE / 'config/prowlarr/prowlarr.db'
API = {'capybarabr.com': 'capybarabr', 'samaritano.cc': 'samaritano'}   # sites com API; os outros não têm busca de versão nova
CATEGORIA = 'reaproveitados'
MINIMO = .5                  # abaixo disso baixaria mais do que reaproveita: pergunta antes
GRANDE = 50 * 1024 * 1024    # arquivo que pode casar só pelo tamanho, se for o único
DISCOS = '/mnt/'             # só apaga em disco montado aqui
CERTEZA = 86400              # "não registrado" pode ser passageiro; "excluído" não


class Recusado(Exception):
    """A operação não é segura ou não vale a pena; nada foi alterado."""


class Falha(Exception):
    """Um programa ou o site não respondeu como devia. Nada ficou pela metade e vale tentar de novo."""


def explicar(e):
    """O que deu errado, sem endereço: o link de download traz a chave pessoal."""
    if isinstance(e, urllib.error.HTTPError):    # aqui só o qBittorrent local usa urllib
        try:
            corpo = ' '.join(e.read(300).decode('utf-8', 'replace').split())[:120]
        except Exception:
            corpo = ''
        return f'erro {e.code}' + (f' ({corpo})' if corpo else '')
    codigo = getattr(getattr(e, 'response', None), 'status_code', None)
    if codigo:
        return f'erro {codigo}' + (' (muitas consultas seguidas)' if codigo == 429 else '')
    if isinstance(e, OSError) and e.errno:
        return {1: 'operação não permitida', 13: 'sem permissão na pasta', 18: 'os arquivos estão em discos diferentes', 28: 'disco cheio', 30: 'disco somente leitura'}.get(e.errno) or os.strerror(e.errno)
    return type(e).__name__


@contextlib.contextmanager
def fase(texto):
    try:
        yield
    except (Recusado, Falha):
        raise
    except Exception as e:
        raise Falha(f'{texto}: {explicar(e)}') from None


# ---------- identificar a mesma obra pelo nome do lançamento
def norma(s):
    return re.sub('[^a-z0-9]', '', s.lower())


def ident(nome):
    n = re.sub(r'\.(mkv|mp4|avi)$', '', nome, flags=re.I)
    s = re.search(r'(?i)[ ._-]S(\d{1,2})((?:[ ._-]?E\d{1,3})*)(?:-E?(\d{1,3}))?(?=[ ._-]|$)', n)
    a = re.search(r'[ ._(-]((?:19|20)\d\d)(?=[ ._)-]|$)', n)
    corte = s or a
    if not corte:
        return None
    eps = {int(e) for e in re.findall(r'(?i)E(\d+)', s[2])} if s else set()
    if s and s[3] and eps:
        eps |= set(range(min(eps), int(s[3]) + 1))
    titulo = n[:corte.start()]
    if s:   # "Serie.2024.S01": o ano às vezes some no outro lançamento
        titulo = re.sub(r'[ ._(-]+(19|20)\d\d\)?$', '', titulo)
    r = re.search(r'(?i)\b(480|576|720|1080|2160)[pi]\b', n)
    return dict(titulo=norma(titulo), busca=re.sub(r'[ ._()-]+', ' ', titulo).strip() + (f' S{int(s[1]):02d}' if s else ' ' + a[1]),
                temporada=int(s[1]) if s else None, eps=eps, ano=a[1] if a and not s else None, res=r[1] if r else None)


def mesma_obra(velho, novo):
    """O candidato cobre o que o torrent antigo tinha? Um pacote da temporada cobre qualquer episódio dela."""
    if not velho or not novo or not velho['titulo'] or any(velho[k] != novo[k] for k in ('titulo', 'temporada', 'ano', 'res')):
        return False
    return not novo['eps'] or bool(velho['eps']) and velho['eps'] <= novo['eps']


# ---------- .torrent
def abrir(conteudo):
    """(info, infohash, arquivos). Só torrents v1, que têm as peças que precisamos conferir."""
    i, info, bruto = 1, None, b''
    if conteudo[:1] != b'd':
        raise Recusado('o site não entregou o .torrent')
    while conteudo[i:i + 1] != b'e':
        k, i = bdec(conteudo, i)
        ini = i
        v, i = bdec(conteudo, i)
        if k == b'info':
            info, bruto = v, conteudo[ini:i]
    if not info or b'pieces' not in info:
        raise Recusado('formato de torrent sem suporte')
    t = lambda b: b.decode('utf-8', 'replace')
    nome = t(info[b'name'])
    brutos = [('/'.join([nome, *map(t, f[b'path'])]), f[b'length'], b'p' in f.get(b'attr', b'')) for f in info[b'files']] if b'files' in info else [(nome, info[b'length'], False)]
    arquivos, pos = [], 0
    for rel, tam, enchimento in brutos:
        if '..' in rel.split('/') or rel.startswith('/') or '\0' in rel or '//' in rel:
            raise Recusado('o torrent tem um caminho inválido')
        arquivos.append(dict(rel=rel, tam=tam, ini=pos, enchimento=enchimento))
        pos += tam
    return info, hashlib.sha1(bruto).hexdigest(), arquivos


def casar(arquivos, locais):
    """{índice: caminho local}. `locais` é [(caminho, tamanho)]."""
    saida, usados = {}, set()
    por_tam = {}
    for p, n in locais:
        por_tam.setdefault(n, []).append(p)
    for i, a in enumerate(arquivos):
        if a['enchimento'] or not a['tam']:
            continue
        c = [p for p in dict.fromkeys(por_tam.get(a['tam'], [])) if p not in usados]
        certo = [p for p in c if os.path.basename(p) == a['rel'].split('/')[-1]]
        p = certo[0] if certo else c[0] if len(c) == 1 and a['tam'] >= GRANDE else None
        if p:
            saida[i] = p
            usados.add(p)
    return saida


def confere(info, a, caminho):
    """Todas as peças que caem inteiras dentro do arquivo batem com o torrent novo."""
    tam, hashes = info[b'piece length'], info[b'pieces']
    k, fim = -(-a['ini'] // tam), (a['ini'] + a['tam']) // tam
    if k >= fim:
        return False    # menor que uma peça: não dá para provar
    with open(caminho, 'rb') as f:
        f.seek(k * tam - a['ini'])
        for k in range(k, fim):
            if hashlib.sha1(f.read(tam)).digest() != hashes[k * 20:k * 20 + 20]:
                return False
    return True


# ---------- sites
def chave(site, banco=None):
    """Endereço e chave de API que o Prowlarr já usa."""
    db = sqlite3.connect(f'file:{banco or PROWLARR}?mode=ro', uri=True)
    try:
        for (cfg,) in db.execute('select Settings from Indexers where Enable=1'):
            s = json.loads(cfg)
            k = (s.get('extraFieldData') or {}).get('apikey')
            if k and s.get('definitionFile') == API.get(site):
                return s['baseUrl'].rstrip('/'), k
    finally:
        db.close()
    return None


class Site:
    def __init__(self, requests, site, base, k):
        if urllib.parse.urlsplit(base).scheme != 'https':
            raise Recusado('o endereço do site não usa HTTPS')
        self.site, self.base = site, base
        self.http = requests.Session()
        self.http.headers.update({'Authorization': 'Bearer ' + k, 'Accept': 'application/json', 'User-Agent': 'tracker-watch/1.0'})

    def pegar(self, link, **kw):
        r = self.http.get(link, timeout=60, **kw)
        if r.status_code == 429:    # o site pediu calma: espera o que ele mandar e tenta uma vez
            espera = r.headers.get('Retry-After', '')
            time.sleep(min(int(espera) if espera.isdigit() else 30, 90))
            r = self.http.get(link, timeout=60, **kw)
        r.raise_for_status()
        return r

    def buscar(self, texto):
        r = self.pegar(self.base + '/api/torrents/filter', params=dict(name=texto, perPage=50))
        return [dict(id=str(x['id']), nome=x['attributes']['name'], hash=(x['attributes'].get('info_hash') or '').lower(), arquivos=[(f['name'], int(f['size'])) for f in x['attributes'].get('files') or []], link=x['attributes'].get('download_link'))
                for x in r.json().get('data', [])]

    def baixar(self, link):
        # O link traz a chave pessoal: só vai para o próprio site e nunca para o registro.
        if urllib.parse.urlsplit(link or '').netloc != urllib.parse.urlsplit(self.base).netloc:
            raise Recusado('o site não entregou o .torrent')
        return self.pegar(link).content


# ---------- decidir
def locais_de(q, t):
    """Arquivos do torrent que estão completos no disco: [(caminho, tamanho)]."""
    saida = []
    for f in json.load(q('torrents/files?hash=' + t['hash'])):
        p = os.path.join(t['save_path'], f['name'])
        try:
            if f['progress'] == 1 and os.stat(p).st_size == f['size']:
                saida.append((p, f['size']))
        except OSError:
            pass
    return saida


def fracao(arquivos, casados):
    total = sum(a['tam'] for a in arquivos if not a['enchimento'])
    return sum(arquivos[i]['tam'] for i in casados) / total if total else 0


def melhor(nome, candidatos, locais):
    """Candidato da mesma obra que mais aproveita o que já existe. Fração None: o site não lista os arquivos."""
    v, opcoes = ident(nome), []
    for c in candidatos:
        if not mesma_obra(v, ident(c['nome'])):
            continue
        arqs = [dict(rel=n, tam=s, enchimento=False) for n, s in c['arquivos']]
        opcoes.append((fracao(arqs, casar(arqs, locais)) if arqs else 0, c))
    return max(opcoes, key=lambda o: o[0], default=None)


def livre_para_apagar(q, t, todos, raizes):
    """Levanta Recusado se qualquer coisa além deste torrent usar os arquivos."""
    fs = json.load(q('torrents/files?hash=' + t['hash']))
    if not fs:
        raise Recusado('não consegui listar os arquivos')
    if any(f['progress'] == 1 and f['size'] >= GRANDE for f in fs):
        raise Recusado('parte dos arquivos já está completa')
    raiz = '/'.join(t['save_path'].split('/')[:3])
    if not raiz.startswith(DISCOS) or not os.path.ismount(raiz):
        raise Recusado('o disco não está montado')
    for f in fs:
        for x in (f['name'], f['name'] + '.!qB'):
            try:
                e = os.stat(os.path.join(t['save_path'], x))
            except OSError:
                continue
            if not t.get('downloaded'):
                raise Recusado('os arquivos já existiam antes deste torrent')
            if f['size'] and f['progress'] < .99 and e.st_size == f['size'] and e.st_blocks * 512 >= f['size'] * .99:
                raise Recusado('um dos arquivos parece completo no disco')
    outros = [o['content_path'].rstrip('/') for o in todos if o['hash'] != t['hash'] and o.get('content_path')]
    for f in fs:
        p = os.path.normpath(os.path.join(t['save_path'], f['name']))
        if any(p == r.rstrip('/') or p.startswith(r.rstrip('/') + '/') for r in raizes):
            raise Recusado('os arquivos estão na pasta da biblioteca')
        if any(p == o or p.startswith(o + '/') for o in outros):
            raise Recusado('outro torrent usa os mesmos arquivos')
        for x in (p, p + '.!qB'):
            try:
                if os.stat(x).st_nlink > 1:
                    raise Recusado('os arquivos também estão ligados a outra pasta')
            except FileNotFoundError:
                pass


def removido(q, h, kind):
    """Confere de novo, na hora, se o tracker ainda diz que o torrent saiu."""
    ms = [tr['msg'].lower() for tr in json.load(q('torrents/trackers?hash=' + h)) if tr['url'].startswith(('http', 'udp'))]
    padrao = 'torrent has been deleted' if kind == 'Exclusão confirmada' else 'unregistered|not registered|not found|não registrado'
    return bool(ms) and all(re.search(padrao, m) for m in ms)


def completo(t):
    return t['progress'] >= 1 and not t['amount_left']


def ainda_removido(q, h, kind):
    """(torrent, todos), relidos agora. Levanta Recusado se a situação mudou."""
    todos = json.load(q('torrents/info'))
    t = next((x for x in todos if x['hash'] == h), None)
    if not t:
        raise Recusado('o torrent já saiu do qBittorrent')
    if t['state'].startswith('checking') or t['state'] == 'moving':
        raise Recusado('o qBittorrent ainda está conferindo o torrent')
    if not removido(q, h, kind):
        raise Recusado('o tracker voltou a reconhecer o torrent')
    return t, todos


def soltar(q, h, kind):
    """Tira do qBittorrent um torrent removido e completo. Os arquivos ficam onde estão."""
    t, _ = ainda_removido(q, h, kind)
    if not completo(t):
        raise Recusado('o torrent não está completo')
    q('torrents/delete', urllib.parse.urlencode(dict(hashes=h, deleteFiles='false')).encode()).read()


def apagar(q, h, kind, raizes):
    """Apaga um torrent removido e incompleto, com os dados parciais."""
    t, todos = ainda_removido(q, h, kind)
    if completo(t) or t['progress'] >= 1:
        raise Recusado('o torrent está completo')
    livre_para_apagar(q, t, todos, raizes)
    q('torrents/delete', urllib.parse.urlencode(dict(hashes=h, deleteFiles='true')).encode()).read()


# ---------- juntar
ENTRADA = config.BASE / 'config/qbittorrent/reseed'    # /config/reseed no contêiner


def adicionar_por_comando(conteudo, h, pasta):
    """Entrega o .torrent ao programa, sem passar pela WebUI."""
    from seeds import docker
    ENTRADA.mkdir(parents=True, exist_ok=True)
    f = ENTRADA / f'troca-{h}.torrent'
    f.write_bytes(conteudo)
    try:
        r = docker('exec', '-u', 'abc', '-e', 'HOME=/config', '-e', 'XDG_CONFIG_HOME=/config', '-e', 'XDG_DATA_HOME=/config', 'qbittorrent',
                   'timeout', '30', '/app/qbittorrent-nox', '--add-stopped=true', '--save-path=' + pasta, '--category=' + CATEGORIA, '/config/reseed/' + f.name, timeout=60)
        return r.returncode, ' '.join((r.stderr or r.stdout or '').split())[:120]
    finally:
        # O qBittorrent lê o arquivo logo depois que o comando volta.
        time.sleep(5)
        f.unlink(missing_ok=True)


def adicionar(q, conteudo, pasta):
    lim = uuid.uuid4().hex
    campos = dict(savepath=pasta, category=CATEGORIA, stopped='true', paused='true', autoTMM='false', contentLayout='Original', skip_checking='false')
    corpo = b''.join(f'--{lim}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in campos.items())
    corpo += f'--{lim}\r\nContent-Disposition: form-data; name="torrents"; filename="t.torrent"\r\nContent-Type: application/x-bittorrent\r\n\r\n'.encode() + conteudo + f'\r\n--{lim}--\r\n'.encode()
    q('torrents/add', corpo, 'multipart/form-data; boundary=' + lim).read()


def juntar(q, conteudo, locais, limite=3600, passo=5, renovar=None):
    """Põe o torrent novo no qBittorrent usando os arquivos que já existem. Devolve (hash, fração reaproveitada).

    `renovar` abre outra sessão: conferir as peças leva minutos, e a sessão antiga pode ter vencido."""
    info, h, arquivos = abrir(conteudo)
    um = lambda: next((t for t in json.load(q('torrents/info')) if t['hash'] == h), None)
    if um():
        return h, None
    with fase('Não consegui ler os arquivos que você já tem'):
        casados = {i: p for i, p in casar(arquivos, locais).items() if confere(info, arquivos[i], p)}
    # Hardlink não atravessa discos: fica o disco com mais dados.
    peso = {}
    for i, p in casados.items():
        r = '/'.join(p.split('/')[:3])
        peso[r] = peso.get(r, 0) + arquivos[i]['tam']
    if not peso:
        raise Recusado('os arquivos não são iguais aos da versão nova')
    raiz = max(peso, key=peso.get)
    casados = {i: p for i, p in casados.items() if p.startswith(raiz + '/')}
    f = fracao(arquivos, casados)
    if f < MINIMO:
        raise Recusado(f'só {f:.0%} dos arquivos serviriam')
    pasta = f'{raiz}/Downloads/{CATEGORIA}'
    feitos, entrou = [], False

    def esperar(seg):
        fim = time.time() + seg
        while not um():
            if time.time() > fim:
                return False
            time.sleep(passo)
        return True

    try:
        with fase('Não consegui ligar os arquivos à versão nova'):
            for i, p in casados.items():
                d = os.path.join(pasta, arquivos[i]['rel'])
                os.makedirs(os.path.dirname(d), exist_ok=True)
                if os.path.exists(d):
                    if not os.path.samefile(d, p):
                        raise Recusado('já existe outro arquivo no destino')
                    continue
                os.link(p, d)
                feitos.append(d)
        if renovar:
            with fase('Não consegui entrar no qBittorrent'):
                q = renovar()
        recusa = ''
        try:
            adicionar(q, conteudo, pasta)
        except Exception as e:
            recusa = explicar(e)
        with fase('O qBittorrent parou de responder'):
            entrou = esperar(3 if recusa else 60)
        if not entrou:
            recusa = recusa or 'não apareceu na lista'
            with fase(f'O qBittorrent recusou o torrent novo: {recusa}. Pelo outro caminho'):
                codigo, aviso = adicionar_por_comando(conteudo, h, pasta)
                entrou = esperar(60)
            if not entrou:
                raise Falha(f'O qBittorrent recusou o torrent novo: {recusa}. Pelo outro caminho: ' + (aviso or f'código {codigo}'))
        with fase('O qBittorrent não conferiu a versão nova'):
            q('torrents/recheck', ('hashes=' + h).encode()).read()
        fim = time.time() + limite
        time.sleep(passo)
        while (t := um())['state'].startswith('checking'):
            if time.time() > fim:
                raise Recusado('a conferência do torrent novo demorou demais')
            time.sleep(passo)
        # As bordas entre um arquivo que existe e um que falta contam como não baixadas.
        if t['progress'] < f * .95 - .02:
            raise Recusado('a conferência do qBittorrent não reconheceu os arquivos')
        with fase('O qBittorrent não iniciou a versão nova'):
            q('torrents/start', ('hashes=' + h).encode()).read()
        return h, f
    except BaseException:
        # Desfaz só o que esta função criou. Os arquivos originais não são tocados.
        if entrou:
            q('torrents/delete', f'hashes={h}&deleteFiles=false'.encode()).read()
        for d in feitos:
            os.unlink(d)
            with contextlib.suppress(OSError):    # só sai se ficou vazia
                os.rmdir(os.path.dirname(d))
        raise


def soltar_antigos(q, nova, antigas):
    """Quando a versão nova termina, tira as antigas do qBittorrent. Os arquivos ficam."""
    ts = {t['hash']: t for t in json.load(q('torrents/info'))}
    if nova not in ts:
        return None
    if ts[nova]['progress'] < 1:
        return 0
    vivas = [h for h in antigas if h in ts]
    if vivas:
        q('torrents/delete', urllib.parse.urlencode(dict(hashes='|'.join(vivas), deleteFiles='false')).encode()).read()
    return len(vivas) or 1


# ---------- plano
REVER = 86400     # procura de novo uma versão nova no máximo uma vez por dia
POR_VEZ = 10
ACOES = ('juntar', 'apagar', 'soltar')


def familia(t):
    """Episódios da mesma temporada e resolução, no mesmo site: um pacote novo pode aproveitar todos."""
    v = ident(t['title'])
    return (t['site'], v['titulo'], v['temporada'], v['ano'], v['res']) if v else (t['site'], t['hash'])


def decidir(q, t, todos, raizes, candidatos, locais):
    """Plano para um torrent removido. `candidatos` é None quando o site não permite procurar."""
    opcao = melhor(t['name'], [c for c in candidatos or [] if c['hash'] != t['hash']], locais)
    if opcao and opcao[0] >= MINIMO:
        return dict(acao='juntar', novo=dict(id=opcao[1]['id'], nome=opcao[1]['nome']), reuso=round(opcao[0], 3), motivo='')
    if opcao and not opcao[1]['arquivos']:
        return dict(acao='conferir', motivo='há versão nova, mas o site não informa os arquivos: ' + opcao[1]['nome'])
    porque = 'há outra versão no site, com arquivos diferentes' if opcao else 'este site não permite procurar versão nova' if candidatos is None else 'não achei versão nova'
    if completo(t):
        return dict(acao='soltar', motivo=porque)
    try:
        livre_para_apagar(q, t, todos, raizes)
    except Recusado as e:
        return dict(acao='conferir', motivo=f'incompleto, mas {e}')
    return dict(acao='apagar', motivo='não terminou de baixar')


def planejar(q, removidos, planos, raizes, site_de, agora, pausa=2, erros=None):
    """Atualiza os planos. `erros` recebe os sites que não responderam. `site_de(site)` devolve um Site, ou None quando não há como procurar."""
    vivos = {t['hash'] for t in removidos}
    planos = {h: p for h, p in planos.items() if h in vivos or p.get('feito') and agora - p['feito'] < 30 * 86400}
    fila = [t for t in removidos if not planos.get(t['hash'], {}).get('feito') and agora - planos.get(t['hash'], {}).get('visto', 0) >= REVER]
    if not fila:
        return planos
    todos = json.load(q('torrents/info'))
    por_hash = {t['hash']: t for t in todos}
    respostas, com_erro, locais = {}, set(), {}
    for r in fila[:POR_VEZ]:
        t = por_hash.get(r['hash'])
        v = ident(r['title'])
        if not t or r['site'] in com_erro:
            continue
        candidatos = []
        try:
            s = site_de(r['site'])
            if s is None:
                candidatos = None
            elif v:
                k = (r['site'], v['busca'])
                if k not in respostas:
                    time.sleep(pausa)
                    respostas[k] = s.buscar(v['busca'])
                candidatos = respostas[k]
        except Exception:
            com_erro.add(r['site'])
            if erros is not None:
                erros.append(r['site'])
            # Sem resposta não dá para dizer que não existe versão nova
            continue
        if not v and s is not None:
            planos[r['hash']] = dict(r, acao='conferir', motivo='não consegui reconhecer o título pelo nome', visto=agora)
            continue
        f = familia(r)
        if f not in locais:
            locais[f] = [a for o in removidos if familia(o) == f and o['hash'] in por_hash for a in locais_de(q, por_hash[o['hash']])]
        planos[r['hash']] = dict(r, **decidir(q, t, todos, raizes, candidatos, locais[f]), visto=agora)
    return planos


def executar(q, planos, h, raizes, site_de, agora, renovar=None):
    """Executa um plano. Devolve (planos alterados, frase).

    Uma recusa vira "conferir", com o motivo. Uma falha mantém o plano, para tentar de novo, e guarda o motivo.
    Nos dois casos vale para todos os que iam para a mesma versão nova."""
    p = planos[h]
    irmaos = [p]
    try:
        with fase('Não consegui concluir'):
            return _executar(q, planos, h, raizes, site_de, agora, renovar, irmaos)
    except Recusado as e:
        return {o['hash']: dict(o, acao='conferir', motivo=str(e), visto=agora) for o in irmaos}, ''
    except Falha as e:
        return {o['hash']: dict(o, falhou=agora, falha=str(e)) for o in irmaos}, ''


def _executar(q, planos, h, raizes, site_de, agora, renovar, afetados):
    p = {k: v for k, v in planos[h].items() if k not in ('falhou', 'falha')}
    if p['acao'] == 'apagar':
        apagar(q, h, p['kind'], raizes)
        return {h: dict(p, feito=agora, resultado='Apagado: não tinha terminado de baixar')}, 'Apaguei ' + p['title'] + ', removido pelo site antes de terminar de baixar'
    if p['acao'] == 'soltar':
        soltar(q, h, p['kind'])
        return {h: dict(p, feito=agora, resultado='Tirado do qBittorrent. Os arquivos ficaram')}, 'Tirei do qBittorrent ' + p['title'] + ', removido pelo site. Os arquivos ficaram'
    irmaos = [o for o in planos.values() if o['acao'] == 'juntar' and not o.get('feito') and o['site'] == p['site'] and o['novo']['id'] == p['novo']['id']]
    por_hash = {t['hash']: t for t in json.load(q('torrents/info'))}
    irmaos = [{k: v for k, v in o.items() if k not in ('falhou', 'falha')} for o in irmaos if o['hash'] in por_hash and removido(q, o['hash'], o['kind'])]
    if not any(o['hash'] == h for o in irmaos):
        raise Recusado('o torrent já saiu do qBittorrent' if h not in por_hash else 'o tracker voltou a reconhecer o torrent')
    afetados[:] = irmaos
    with fase('O site não respondeu à busca'):
        s = site_de(p['site'])
        achados = s.buscar(ident(p['title'])['busca'])
    c = next((c for c in achados if c['id'] == p['novo']['id']), None)
    if not c:
        raise Recusado('a versão nova não está mais no site')
    with fase('O site não entregou o .torrent'):
        conteudo = s.baixar(c['link'])
    nova, f = juntar(q, conteudo, [a for o in irmaos for a in locais_de(q, por_hash[o['hash']])], renovar=renovar)
    texto = 'Trocado por ' + c['nome'] + (f', com {f:.0%} reaproveitado' if f else ', que já estava no qBittorrent')
    return {o['hash']: dict(o, feito=agora, nova=nova, resultado=texto) for o in irmaos}, f'Troquei {len(irmaos)} ' + ('torrent removido' if len(irmaos) == 1 else 'torrents removidos') + f' por {c["nome"]}' + (f', reaproveitando {f:.0%}' if f else '')


def limpar_trocados(q, planos):
    """Tira do qBittorrent os antigos cuja versão nova já terminou. Devolve os planos alterados."""
    novas, saida = {}, {}
    for h, p in planos.items():
        if p.get('nova') and not p.get('limpo'):
            novas.setdefault(p['nova'], []).append(h)
    for nova, antigas in novas.items():
        if soltar_antigos(q, nova, antigas):
            saida.update({h: dict(planos[h], limpo=True) for h in antigas})
    return saida
