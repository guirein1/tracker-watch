"""Tudo o que se configura pela tela: trackers, conexões, pastas, regras, limites e avisos.

Fica em config.json, na pasta de dados. Chaves e senhas digitadas ficam separadas, em segredos.json, e nunca
voltam para a tela.

Este módulo não importa nenhum outro do app: todos leem daqui, sempre o valor atual."""
import copy, json, os, re, shutil, sqlite3, threading, time, urllib.parse, xml.etree.ElementTree as et
from collections.abc import Mapping
from pathlib import Path

VERSAO = '0.1.0'
CODIGO = Path(__file__).resolve().parent
PASTA = Path(os.environ.get('TRACKERWATCH_DADOS') or CODIGO / 'dados')     # tudo que o app grava fica aqui, e é pessoal
DOCKER = os.environ.get('TRACKERWATCH_DOCKER') == '1'                      # dentro do pacote Docker
trava = threading.RLock()

# ---------- sistemas que o app entende
SISTEMAS = {
    'unit3d': 'UNIT3D (usado por muitos trackers)',
    'asc': 'Amigos Share',
    'caixa': 'Só caixa e H&R, em /mailbox e /hnr',
    'auto': 'Descobrir depois do login',
    'outro': 'Outro: acompanhar só pelo qBittorrent',
}
LEGIVEIS = ('unit3d', 'asc', 'caixa')          # o app sabe ler estes
COM_PEDIDOS = ('unit3d', 'asc')
PEDIDOS = ('nao', 'clique', 'sozinho')
HISTORICO = ('nada', 'preavisos', 'tudo')      # quais listas de seed do site são só histórico, não pendência

# ---------- limites: (padrão, mínimo, máximo)
LIMITES = {
    'leitura_min': (30, 15, 60),        # acima de 60 o próprio app trata a leitura como velha
    'buscas_dia': (4, 1, 20),
    'busca_intervalo_min': (90, 30, 720),
    'prontos_max': (10, 1, 50),
    'aproveitar_pct': (50, 20, 100),
    'certeza_h': (24, 6, 168),
    'disco_torrents': (20, 5, 500),
}
AVISOS = {
    'servidor': 'https://ntfy.sh', 'silencio_de': 22, 'silencio_ate': 8, 'resumo_as': 9, 'confirmar_min': 5, 'repetir_h': 12,
}
PASTAS_CATEGORIA = ('Doramas', 'Programas de TV', 'Desenhos')
APPS = {'radarr': 'Radarr', 'sonarr': 'Sonarr', 'qbittorrent': 'qBittorrent'}


def _t(dominio, nome, sistema, **k):
    return dict(dict(dominio=dominio, endereco=dominio, nome=nome, sistema=sistema, ler=True, pedidos='nao', historico='nada',
                     cloudflare=False, anuncio=[], prowlarr='', indexador=''), **k)


# Sites em que o app já foi usado. Só poupam digitação: nada é lido antes de você adicionar e entrar.
CONHECIDOS = (
    dict(nome='CapybaraBR', endereco='capybarabr.com', sistema='unit3d', historico='tudo', cloudflare=True),
    dict(nome='Samaritano', endereco='samaritano.cc', sistema='unit3d', historico='preavisos'),
    dict(nome='Amigos Share Club', endereco='amigos-share.club', sistema='asc'),
    dict(nome='DirtyBytes', endereco='dirtybytes.net', sistema='caixa'),
    dict(nome='DigitalCore', endereco='digitalcore.club', sistema='caixa'),
)


def inicial():
    """Configuração de quem acabou de instalar: sem trackers, e com os endereços mais comuns."""
    host = lambda app, porta: f'http://{app if DOCKER else "127.0.0.1"}:{porta}'
    return dict(
        versao=1,
        trackers=[],
        conexoes=dict(
            radarr=dict(url=host('radarr', 7878), manual=True),
            sonarr=dict(url=host('sonarr', 8989), manual=True),
            qbittorrent=dict(url=host('qbittorrent', 8080), manual=True, conteiner='qbittorrent'),
        ),
        pastas=dict(base=os.environ.get('TRACKERWATCH_BASE', '/srv/media-stack'), discos=os.environ.get('TRACKERWATCH_DISCOS', '/mnt/'), categoria='reaproveitados'),
        limites={k: v[0] for k, v in LIMITES.items()},
        avisos=dict(AVISOS),
        titulos=dict(
            perfis_original=[],
            pastas={'Doramas': ['doramas'], 'Programas de TV': ['programas de tv'], 'Desenhos': ['desenhos', 'novos desenhos animados']},
            texto_original='Preferência por áudio original e legendas PT-BR ou dual.',
            texto_padrao='Preferência por dual áudio com PT-BR.',
        ),
    )


# ---------- guardar
def _gravar(nome, valor):
    p = PASTA / nome
    tmp = p.with_name(p.name + f'.{os.getpid()}.tmp')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump(valor, f, ensure_ascii=False, indent=1)
    tmp.replace(p)


def _completar(d):
    """Junta o que falta com os valores iniciais, para uma versão nova do app abrir um config.json antigo."""
    base = inicial()
    if not isinstance(d.get('trackers'), list):
        raise ValueError('trackers')
    saida = dict(base, **{k: v for k, v in d.items() if k not in base})
    saida['trackers'] = [_t(**{k: v for k, v in t.items()}) for t in d['trackers']]
    for k in ('conexoes', 'pastas', 'limites', 'avisos', 'titulos'):
        saida[k] = dict(base[k], **(d.get(k) or {}))
    for a in APPS:
        saida['conexoes'][a] = dict(base['conexoes'][a], **saida['conexoes'][a])
    return saida


_dados = None
problema = ''


def carregar():
    """Lê config.json. Se estiver quebrado, usa a cópia anterior e avisa, sem apagar o arquivo ruim."""
    global _dados, problema
    with trava:
        problema = ''
        try:
            _dados = _completar(json.loads((PASTA / 'config.json').read_text('utf-8')))
            return _dados
        except FileNotFoundError:
            _dados = inicial()
            return _dados
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            problema = 'O arquivo config.json está com defeito. '
        try:
            _dados = _completar(json.loads((PASTA / 'config.anterior.json').read_text('utf-8')))
            problema += 'Estou usando a configuração anterior.'
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            _dados = inicial()
            problema += 'Estou usando a configuração inicial.'
        return _dados


def dados():
    return _dados or carregar()


def salvar(novo):
    """Troca a configuração inteira de uma vez, guardando a anterior."""
    global _dados, problema
    with trava:
        atual = PASTA / 'config.json'
        if atual.exists():
            shutil.copy2(atual, PASTA / ('config.quebrado.json' if problema else 'config.anterior.json'))
        _gravar('config.json', novo)
        _dados, problema = novo, ''


def garantir_arquivo():
    if not (PASTA / 'config.json').exists():
        salvar(dados())
    if not arquivo_regras().exists():
        _gravar('trackers.json', dict(margem_horas=6, padrao_privado=dict(nome='Regra geral', min_seed_horas=168), trackers={}))


def mudar(parte, valores):
    with trava:
        d = copy.deepcopy(dados())
        d[parte] = dict(d[parte], **valores)
        salvar(d)


# ---------- ler
class Sites(Mapping):
    """{domínio: nome} dos trackers configurados agora. Quem percorre vê uma foto, mesmo que a lista mude no meio."""
    def foto(self):
        return {t['dominio']: t['nome'] for t in dados()['trackers']}

    def __getitem__(self, k):
        return self.foto()[k]

    def __iter__(self):
        return iter(self.foto())

    def __len__(self):
        return len(dados()['trackers'])

    def items(self):
        return self.foto().items()


sites = Sites()


def tracker(dominio):
    return next((t for t in dados()['trackers'] if t['dominio'] == dominio), None)


def legivel(dominio):
    """O app deve abrir este site sozinho?"""
    t = tracker(dominio)
    return bool(t and t['ler'] and t['sistema'] in LEGIVEIS)


def com_pedidos(*modos):
    return [t['dominio'] for t in dados()['trackers'] if t['sistema'] in COM_PEDIDOS and t['ler'] and t['pedidos'] in (modos or ('clique', 'sozinho'))]


def _casa(host, dominio):
    return host == dominio or host.endswith('.' + dominio)


def site_de(host):
    """Tracker configurado que usa este endereço de anúncio, ou o próprio endereço."""
    for t in dados()['trackers']:
        if any(_casa(host, d) for d in [t['dominio'], *t['anuncio']]):
            return t['dominio']
    return host


def norma(s):
    return re.sub('[^a-z0-9]', '', s.lower())


def marca(dominio):
    """Trecho do nome que o Radarr e o Sonarr dão a este site nos indexadores."""
    t = tracker(dominio)
    return norma(t['indexador'] or t['nome'])


def limite(nome):
    return dados()['limites'][nome]


def aviso(nome):
    return dados()['avisos'][nome]


def base():
    return Path(dados()['pastas']['base'])


def pasta_config():
    return base() / 'config'


# ---------- conexões
class SemChave(Exception):
    pass


def segredos():
    try:
        return json.loads((PASTA / 'segredos.json').read_text('utf-8'))
    except (OSError, ValueError):
        return {}


def guardar_segredo(app, valor):
    with trava:
        s = segredos()
        if valor is None:
            if s.pop(app, None) is None:
                return
        else:
            s[app] = valor
        _gravar('segredos.json', s)


def conexao(app):
    return dados()['conexoes'][app]


def url(app):
    return conexao(app)['url']


def chave_do_arquivo(app, raiz=None):
    try:
        k = et.parse((raiz or base()) / 'config' / app / 'config.xml').findtext('ApiKey')
    except (OSError, et.ParseError):
        k = None
    if not k:
        raise SemChave(f'Não achei a chave do {APPS[app]} na pasta dele')
    return k


def chave(app):
    if not conexao(app)['manual']:
        return chave_do_arquivo(app)
    k = segredos().get(app)
    if not k:
        raise SemChave(f'Falta a chave do {APPS[app]}')
    return k


def login_do_radarr(raiz=None):
    db = sqlite3.connect(f"file:{(raiz or base()) / 'config/radarr/radarr.db'}?mode=ro", uri=True)
    try:
        s = json.loads(db.execute('select settings from downloadclients').fetchone()[0])
        return dict(username=s['username'], password=s['password'])
    except (sqlite3.Error, TypeError, KeyError, ValueError):
        raise SemChave('Não achei o qBittorrent cadastrado no Radarr') from None
    finally:
        db.close()


def login_qbittorrent():
    if not conexao('qbittorrent')['manual']:
        return login_do_radarr()
    s = segredos().get('qbittorrent')
    if not s:
        raise SemChave('Falta o usuário e a senha do qBittorrent')
    return s


# ---------- conferir o que veio da tela. Sempre ValueError com uma frase que dê para entender
HOST = re.compile(r'(?=.{4,253}$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+')
# Estes começos já são nomes de arquivos do app: formulario-site.json, por exemplo.
RESERVADOS = ('formulario-', 'leitura-', 'check-', 'teste-')


def _texto(v, nome, maximo, minimo=0):
    if not isinstance(v, str) or re.search(r'[\x00-\x1f]', v):
        raise ValueError(f'{nome}: texto inválido.')
    v = v.strip()
    if not minimo <= len(v) <= maximo:
        raise ValueError(f'Preencha: {nome}.' if len(v) < minimo else f'{nome}: use até {maximo} letras.')
    return v


def _inteiro(v, nome, menor, maior):
    if type(v) is not int or not menor <= v <= maior:
        raise ValueError(f'{nome}: use um número inteiro de {menor} a {maior}.')
    return v


def _um_de(v, opcoes, nome):
    if v not in opcoes:
        raise ValueError(f'{nome}: opção inválida.')
    return v


def host(v, nome='Endereço do site'):
    """Aceita o endereço colado do navegador e fica só com o nome do site."""
    v = _texto(v, nome, 300, 1).lower()
    if v.startswith('http://'):
        raise ValueError(f'{nome}: o site precisa usar HTTPS.')
    try:
        u = urllib.parse.urlsplit(v if '://' in v else 'https://' + v)
        h, porta = u.hostname or '', u.port
    except ValueError:
        h, porta = '', None
    if u.scheme != 'https' or porta not in (None, 443) or u.username or not HOST.fullmatch(h) or re.fullmatch(r'[\d.]+', h) or h.startswith(RESERVADOS):
        raise ValueError(f'{nome}: não reconheci. Use algo como exemplo.org.')
    return h


def conferir_tracker(v, antigo=None):
    endereco = host(v.get('endereco'))
    dominio = antigo['dominio'] if antigo else re.sub(r'^www\.', '', endereco)
    anuncio = v.get('anuncio') or []
    if not isinstance(anuncio, list) or len(anuncio) > 10:
        raise ValueError('Endereços de anúncio: use até 10, separados por vírgula.')
    t = _t(dominio, _texto(v.get('nome'), 'Nome', 40, 1), _um_de(v.get('sistema'), SISTEMAS, 'Sistema'), endereco=endereco,
           ler=v.get('ler') is not False, pedidos=_um_de(v.get('pedidos', 'nao'), PEDIDOS, 'Pedidos'), historico=_um_de(v.get('historico', 'nada'), HISTORICO, 'Avisos de seed'),
           cloudflare=v.get('cloudflare') is True, anuncio=sorted({host(a, 'Endereço de anúncio') for a in anuncio} - {dominio}),
           prowlarr=antigo['prowlarr'] if antigo else '', indexador=_texto(v.get('indexador', ''), 'Nome no Radarr e no Sonarr', 60))
    if t['indexador'] and len(norma(t['indexador'])) < 3 or not norma(t['indexador'] or t['nome']) and t['sistema'] in COM_PEDIDOS:
        raise ValueError('Nome no Radarr e no Sonarr: use pelo menos 3 letras ou números.')
    if t['sistema'] not in COM_PEDIDOS:
        t['pedidos'] = 'nao'
    return t


def salvar_tracker(v, dominio=None):
    """Adiciona (sem `dominio`) ou edita. Devolve o domínio."""
    with trava:
        d = copy.deepcopy(dados())
        antigo = next((t for t in d['trackers'] if t['dominio'] == dominio), None)
        if dominio and not antigo:
            raise ValueError('Este tracker não existe mais. Atualize a página.')
        t = conferir_tracker(v, antigo)
        for o in d['trackers']:
            if o is antigo:
                continue
            for h in [t['dominio'], t['endereco'], *t['anuncio']]:
                if any(_casa(h, x) or _casa(x, h) for x in [o['dominio'], o['endereco'], *o['anuncio']]):
                    raise ValueError(f'{h} já pertence ao tracker {o["nome"]}.')
            if o['nome'].lower() == t['nome'].lower():
                raise ValueError('Já existe um tracker com este nome.')
        if antigo:
            d['trackers'][d['trackers'].index(antigo)] = t
        elif len(d['trackers']) >= 40:
            raise ValueError('O limite é de 40 trackers.')
        else:
            d['trackers'].append(t)
        salvar(d)
        return t['dominio']


def remover_tracker(dominio):
    with trava:
        d = copy.deepcopy(dados())
        d['trackers'] = [t for t in d['trackers'] if t['dominio'] != dominio]
        if len(d['trackers']) == len(dados()['trackers']):
            raise ValueError('Este tracker já foi removido.')
        salvar(d)


def definir_sistema(dominio, sistema):
    """Resultado de "Descobrir depois do login". Não mexe em quem já tem sistema escolhido."""
    with trava:
        d = copy.deepcopy(dados())
        t = next((t for t in d['trackers'] if t['dominio'] == dominio), None)
        if not t or t['sistema'] != 'auto':
            return False
        t['sistema'] = sistema if sistema in LEGIVEIS else 'outro'
        salvar(d)
        return True


def conferir_conexao(app, v):
    """(conexão, segredo ou None). Não guarda nada: quem chama testa antes."""
    _um_de(app, APPS, 'Programa')
    u = _texto(v.get('url'), 'Endereço', 200, 1).rstrip('/')
    try:
        p = urllib.parse.urlsplit(u)
        ok = p.scheme in ('http', 'https') and p.hostname and p.port != 0 and not (p.username or p.password or p.query or p.fragment)
    except ValueError:
        ok = False
    if not ok or re.search(r'\s', u):
        raise ValueError('Endereço: use algo como http://127.0.0.1:7878.')
    manual, antes = v.get('manual') is True, conexao(app)
    if not manual and (DOCKER or p.hostname not in ('127.0.0.1', 'localhost', '::1')):
        raise ValueError('A leitura automática da chave só vale para programas neste computador. Para outro endereço, digite a chave.')
    nova = dict(antes, url=u, manual=manual)
    if app == 'qbittorrent':
        nova['conteiner'] = _texto(v.get('conteiner', ''), 'Nome do contêiner', 60, 1)
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', nova['conteiner']):
            raise ValueError('Nome do contêiner: use letras, números, ponto, hífen e sublinhado.')
    if not manual:
        return nova, None
    if app == 'qbittorrent':
        usuario, senha = v.get('usuario') or '', v.get('senha') or ''
        novo = dict(username=_texto(usuario, 'Usuário', 200, 1), password=senha) if senha and isinstance(senha, str) and len(senha) <= 500 else None
    else:
        k = _texto(v.get('chave') or '', 'Chave de API', 200)
        novo = k or None
        if k and not re.fullmatch(r'[A-Za-z0-9_-]{8,}', k):
            raise ValueError('Chave de API: não parece válida.')
    if not novo:
        # A chave guardada só vale para o endereço em que foi digitada: assim ela nunca vai parar em outro lugar.
        if not (antes['manual'] and antes['url'] == u and segredos().get(app)):
            raise ValueError('Digite a senha.' if app == 'qbittorrent' else 'Digite a chave de API.')
        novo = segredos()[app]
    return nova, novo


def salvar_conexao(app, nova, segredo):
    with trava:
        if segredo is not None:
            guardar_segredo(app, segredo)
        mudar('conexoes', {app: nova})
        if segredo is None:
            guardar_segredo(app, None)


def salvar_pastas(v):
    b = _texto(v.get('base'), 'Pasta dos programas', 300, 2)
    if not b.startswith('/') or '..' in b.split('/'):
        raise ValueError('Pasta dos programas: use o caminho completo, começando com /.')
    b = os.path.normpath(b)
    if not (Path(b) / 'config').is_dir():
        raise ValueError('Pasta dos programas: não achei a pasta config dentro dela.')
    for a in ('radarr', 'sonarr'):
        if not conexao(a)['manual']:
            try:
                chave_do_arquivo(a, Path(b))
            except SemChave as e:
                raise ValueError(f'{e}. Nada foi alterado.') from None
    if not conexao('qbittorrent')['manual']:
        try:
            login_do_radarr(Path(b))
        except (SemChave, sqlite3.Error):
            raise ValueError('Não achei o qBittorrent cadastrado no Radarr desta pasta. Nada foi alterado.') from None
    d = _texto(v.get('discos'), 'Onde os discos são montados', 60, 3).rstrip('/') + '/'
    # O resto do app conta com discos em /pasta/disco. É também a trava que impede apagar fora deles.
    if not re.fullmatch(r'/[A-Za-z0-9_-]+/', d):
        raise ValueError('Onde os discos são montados: use uma pasta só, como /mnt/.')
    if not Path(d).is_dir():
        raise ValueError(f'Onde os discos são montados: {d} não existe.')
    c = _texto(v.get('categoria'), 'Categoria dos reaproveitados', 40, 1)
    if not re.fullmatch(r'[\w-]+', c):
        raise ValueError('Categoria dos reaproveitados: use letras, números, hífen e sublinhado.')
    mudar('pastas', dict(base=b, discos=d, categoria=c))


def salvar_limites(v):
    novos = {}
    for k, (_, menor, maior) in LIMITES.items():
        if k in v:
            novos[k] = _inteiro(v[k], 'Limite', menor, maior)
    if not novos:
        raise ValueError('Nenhum limite para salvar.')
    mudar('limites', novos)


def salvar_avisos(v):
    s = _texto(v.get('servidor'), 'Servidor', 200, 1).rstrip('/')
    try:
        p = urllib.parse.urlsplit(s)
        ok = p.scheme in ('http', 'https') and p.hostname and not (p.username or p.query or p.fragment or p.path)
        p.port
    except ValueError:
        ok = False
    if not ok:
        raise ValueError('Servidor: use algo como https://ntfy.sh.')
    novos = dict(servidor=s)
    for k, nome, menor, maior in (('silencio_de', 'Início do silêncio', 0, 23), ('silencio_ate', 'Fim do silêncio', 0, 23), ('resumo_as', 'Hora do resumo', 0, 21),
                                  ('confirmar_min', 'Esperar antes de avisar', 1, 120), ('repetir_h', 'Repetir depois de', 1, 168)):
        novos[k] = _inteiro(v.get(k), nome, menor, maior)
    mudar('avisos', novos)


def salvar_titulos(v):
    perfis = v.get('perfis_original')
    if not isinstance(perfis, list) or len(perfis) > 100 or any(type(p) is not int for p in perfis):
        raise ValueError('Perfis: escolha na lista.')
    pastas = {}
    for c in PASTAS_CATEGORIA:
        nomes = (v.get('pastas') or {}).get(c, [])
        if not isinstance(nomes, list) or len(nomes) > 20:
            raise ValueError(f'Pastas de {c}: use até 20 nomes.')
        pastas[c] = [n for n in (_texto(n, f'Pastas de {c}', 80).strip('/').lower() for n in nomes) if n]
    mudar('titulos', dict(perfis_original=sorted(set(perfis)), pastas=pastas, texto_original=_texto(v.get('texto_original'), 'Texto para áudio original', 300),
                          texto_padrao=_texto(v.get('texto_padrao'), 'Texto para os outros', 300)))


def categoria(app, caminho, perfil):
    if app == 'radarr':
        return 'Filmes'
    t, p = dados()['titulos'], caminho.lower()
    na = lambda c: any('/' + n + '/' in p for n in t['pastas'].get(c, []))
    return 'Doramas' if na('Doramas') or perfil in t['perfis_original'] else next((c for c in ('Programas de TV', 'Desenhos') if na(c)), 'Séries')


# ---------- regras de H&R, em trackers.json. O app muda só o que foi editado
CAMPOS_REGRA = {'min_seed_horas': (0, 8760), 'limiar_pct': (0, 100), 'ratio_alternativo': (0, 100), 'upload_proprio_horas': (0, 8760)}


def arquivo_regras():
    return PASTA / 'trackers.json'


def ler_regras():
    """O conteúdo, ou None se não existir ou estiver quebrado."""
    try:
        r = json.loads(arquivo_regras().read_text('utf-8-sig'))
        return r if isinstance(r.get('trackers'), dict) and isinstance(r.get('padrao_privado'), dict) else None
    except (OSError, ValueError, AttributeError):
        return None


def dominios_da_regra(t, regras):
    """Entradas do arquivo que valem para este tracker."""
    return [k for k in regras['trackers'] if any(_casa(h, k) or _casa(k, h) for h in [t['dominio'], *t['anuncio']])]


def regra_do(dominio, regras=None):
    regras = regras or ler_regras()
    t = tracker(dominio)
    if not regras or not t:
        return None
    ks = dominios_da_regra(t, regras)
    r = regras['trackers'][ks[0]] if ks else regras['padrao_privado']
    return dict({k: r.get(k) for k in CAMPOS_REGRA}, sem_hr=bool(r.get('sem_hr')), inclui_limiar=bool(r.get('inclui_limiar')), propria=bool(ks))


def _numero(v, nome, menor, maior):
    if type(v) not in (int, float) or not menor <= v <= maior:
        raise ValueError(f'{nome}: use um número de {menor} a {maior}.')
    return v


def _campos_da_regra(v):
    """(o que gravar, o que tirar). Campo vazio sai da regra."""
    nomes = dict(min_seed_horas='Horas de seed', limiar_pct='Só conta depois de baixar', ratio_alternativo='Ratio que dispensa o tempo', upload_proprio_horas='Horas para o que você enviou')
    por, tirar = {}, []
    for k, (menor, maior) in CAMPOS_REGRA.items():
        if v.get(k) is None:
            tirar.append(k)
        else:
            por[k] = _numero(v[k], nomes[k], menor, maior)
    if 'min_seed_horas' not in por:
        raise ValueError('Preencha as horas de seed.')
    for k in ('sem_hr', 'inclui_limiar'):
        if v.get(k) is True:
            por[k] = True
        else:
            tirar.append(k)
    return por, tirar


def _gravar_regras(regras):
    p = arquivo_regras()
    bruto = p.read_bytes()
    shutil.copy2(p, p.with_name('trackers.json.antes-do-painel'))
    texto = json.dumps(regras, ensure_ascii=False, indent=2) + '\n'
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_bytes((b'\xef\xbb\xbf' if bruto.startswith(b'\xef\xbb\xbf') else b'') + texto.encode())
    tmp.chmod(p.stat().st_mode & 0o777)
    tmp.replace(p)


def salvar_regra(dominio, v):
    """`dominio` vazio muda a regra geral e a margem. `v['propria']` falso volta o tracker para a regra geral."""
    with trava:
        regras = ler_regras()
        if not regras:
            raise ValueError('Não encontrei as regras de H&R (trackers.json).')
        if not dominio:
            regras['margem_horas'] = _numero(v.get('margem_horas'), 'Margem', 0, 720)
            alvos = [regras['padrao_privado']]
        else:
            t = tracker(dominio)
            if not t:
                raise ValueError('Este tracker não existe mais. Atualize a página.')
            ks = dominios_da_regra(t, regras)
            if v.get('propria') is False:
                for k in ks:
                    del regras['trackers'][k]
                if ks:
                    _gravar_regras(regras)
                return
            alvos = [regras['trackers'].setdefault(k, dict(nome=t['nome'])) for k in ks or [t['dominio'], *t['anuncio']]]
        por, tirar = _campos_da_regra(v)
        for r in alvos:
            r.update(por)
            for k in tirar:
                r.pop(k, None)
        _gravar_regras(regras)


# ---------- Prowlarr: só leitura do banco, porque a API esconde as chaves dos sites
def indexadores_prowlarr():
    """[(nome, definição, endereço, tem chave de API)] dos indexadores ligados."""
    db = sqlite3.connect(f"file:{pasta_config() / 'prowlarr/prowlarr.db'}?mode=ro", uri=True)
    try:
        saida = []
        for nome, cfg in db.execute('select Name, Settings from Indexers where Enable=1'):
            s = json.loads(cfg)
            saida.append(dict(nome=nome, definicao=s.get('definitionFile') or '', base=(s.get('baseUrl') or '').rstrip('/'), chave=(s.get('extraFieldData') or {}).get('apikey') or ''))
        return saida
    finally:
        db.close()


def no_prowlarr(dominio, lista):
    """O indexador deste tracker: pelo nome da definição, se já se sabe qual é, ou pelo endereço."""
    t = tracker(dominio)
    if not t:
        return None
    if t['prowlarr']:
        return next((i for i in lista if i['definicao'] == t['prowlarr']), None)
    hosts = [t['dominio'], t['endereco']]
    return next((i for i in lista if any(_casa(urllib.parse.urlsplit(i['base']).hostname or '', h) for h in hosts)), None)


def definicao(nome):
    """O que a definição que o Prowlarr já baixou diz do site: {tipo, unit3d, horas, link}. Lida no lugar; nada é copiado."""
    if not re.fullmatch(r'[\w-]+(?:\.[\w-]+)*', nome or ''):
        return {}
    pasta = pasta_config() / 'prowlarr/Definitions'
    for p in (pasta / 'Custom' / (nome + '.yml'), pasta / (nome + '.yml')):
        try:
            t = p.read_text('utf-8', 'replace')
        except OSError:
            continue
        um = lambda padrao: (re.search(padrao, t, re.M) or [None, ''])[1]
        seg = um(r'^\s+minimumseedtime:[^\n]*\n(?:\s*#[^\n]*\n)*\s+text:\s*["\']?(\d+)')
        return dict(tipo=um(r'^type:\s*["\']?([\w-]+)'), unit3d=bool(re.search(r'^\s*-?\s*path:\s*["\']?/?api/torrents/filter\b', t, re.M)),
                    horas=round(int(seg) / 3600, 1) if seg else None, link=um(r'^links:\s*\n\s*-\s*["\']?(https?://[^\s"\']+)'))
    return {}


def sugestoes():
    """Sites privados ligados no Prowlarr que ainda não estão aqui, prontos para a ficha de tracker novo."""
    saida, usados = [], [h for t in dados()['trackers'] for h in (t['dominio'], t['endereco'], *t['anuncio'])]
    definicoes = {t['prowlarr'] for t in dados()['trackers']} - {''}
    try:
        indexadores = indexadores_prowlarr()
    except sqlite3.Error:
        indexadores = []    # a pasta do Prowlarr é opcional
    for i in indexadores:
        d = definicao(i['definicao'])
        try:
            h = host(i['base'] or d.get('link') or '')
        except ValueError:
            continue
        if d.get('tipo') == 'public' or i['definicao'] in definicoes or any(_casa(h, u) or _casa(u, h) for u in usados):
            continue
        usados.append(h)
        nome = re.sub(r'\s*\((?:API|Prowlarr)\)', '', i['nome'], flags=re.I).strip()[:40]
        c = next((c for c in CONHECIDOS if _casa(h, c['endereco'])), {})
        saida.append(dict(dict(nome=nome, endereco=h, sistema='unit3d' if d.get('unit3d') else 'auto'), **{k: v for k, v in c.items() if k != 'nome'}, horas=d.get('horas')))
    return saida + [dict(c) for c in CONHECIDOS if not any(_casa(c['endereco'], u) or _casa(u, c['endereco']) for u in usados)]
