"""Regras dos pedidos: o que procurar, quando, e como interpretar a lista do site.
Nada aqui abre janela nem acessa a rede."""
import re
from unicodedata import normalize

POR_DIA = 4             # buscas automáticas por site a cada 24 horas
ENTRE = 90 * 60         # intervalo mínimo entre buscas automáticas no mesmo site
ESPERANDO = 10          # com tantos prontos sem resposta, para de procurar mais
VALE = 900              # uma conferência libera a aprovação por 15 minutos
GUARDAR = 90 * 86400    # não procura o mesmo item de novo antes disso

FILA, BUSCANDO = 'Na fila', 'Em conferência'
LIVRE, DUPLICATA, INCERTO = 'Sem correspondência', 'Possível duplicata', 'Inconclusivo'
EXISTE = 'Já existe'
# O formulário destes sites diz quantas versões da obra já existem lá: serve de prova quando a busca do Sonarr falha.
CONFERE_NO_SITE = ('amigos-share.club',)
SEM_BUSCA = 'sem busca'
INDEXADOR = {'capybarabr.com': 'capybara', 'samaritano.cc': 'samaritano', 'amigos-share.club': 'amigos'}
# UNIT3D: "There is no result in database for query" / "Não há resultado no banco de dados para consulta"
VAZIO = r'no results?\b|(?:n[ãa]o h[áa]|sem|nenhum) resultados?|no records|nenhum resultado|nenhum pedido|no requests found|não foram encontrados|nada encontrado|nothing to show|nenhum[^.\n]{0,40}encontrad'


def norma(s):
    return re.sub('[^a-z0-9]', '', normalize('NFKD', s).lower())


def sem_ano(titulo):
    """O Sonarr às vezes põe o ano no título: "Uma Série (2023)". No site o pedido raramente vem assim."""
    return re.sub(r'\s*\((?:19|20)\d\d\)\s*$', '', titulo or '') or titulo


def com_ano(item):
    return sem_ano(item['title']) + (f" ({item['year']})" if item.get('year') else '')


def termos(item):
    """Título e título original. Ignora o original em outro alfabeto: de "貞子3D" sobraria só "3d", que casa com tudo."""
    saida = [sem_ano(item['title'])]
    o = sem_ano(item.get('original') or '')
    letras = sum(c.isalnum() for c in o)
    if norma(o) and norma(o) != norma(saida[0]) and len(norma(o)) >= letras * .6:
        saida.append(o)
    return saida


def julgar(item, termo, dados):
    """Lê o que a página mostra depois de filtrar por `termo`. `dados['rows']` só traz pedidos, sem botões nem avisos.

    Só afirma "vazio" com prova: o texto do site, ou uma lista que tinha pedidos antes do filtro e ficou sem nenhum
    em duas leituras seguidas (`antes` e `estavel`)."""
    if not dados or norma(termo) not in {norma(q) for q in dados['queries']}:
        return INCERTO, []
    alvo = {norma(t) for t in termos(item)} - {''}
    iguais = [r for r in dados['rows'] if any(t in norma(r) for t in alvo)]
    if iguais:
        return DUPLICATA, iguais[:8]
    provado = dados.get('estavel') and dados.get('antes', 0) > len(dados['rows'])
    # Lista que já estava sem nenhum pedido antes do filtro não carregou direito.
    if not dados['rows'] and (dados['empty'] and dados.get('antes') != 0 or provado):
        return LIVRE, []
    if dados['rows'] and provado:    # o site achou parecidos, com outro nome: quem decide é o dono
        return DUPLICATA, dados['rows'][:8]
    return INCERTO, []


def por_que_incerto(termo, dados):
    if not dados:
        return 'Não consegui ler a lista de pedidos'
    if norma(termo) not in {norma(q) for q in dados['queries']}:
        return 'O campo de busca do site não ficou com o título'
    return 'O site não filtrou a lista de pedidos' if dados['rows'] else 'A lista de pedidos não carregou'


def escolher(pendentes, checks, site, agora):
    """Próximo item para a busca automática neste site, ou None."""
    autos = sorted((c for c in checks if c.get('auto') and c['site'] == site), key=lambda c: -c['criado'])
    if autos and agora - autos[0]['criado'] < ENTRE or sum(agora - c['criado'] < 86400 for c in autos) >= POR_DIA:
        return None
    if travado(autos):
        return None
    if sum(c['result'] == LIVRE and not c.get('approved') and not c.get('descartado') for c in checks) >= ESPERANDO:
        return None
    vistos = {c['item']['id'] for c in checks}
    livres = [x for x in pendentes if x['id'] not in vistos]
    return max(livres, key=lambda x: (x.get('year') or 0, x['id']), default=None)


def travado(autos):
    """Três buscas seguidas sem conclusão: a página deve ter mudado, insistir não ajuda."""
    feitas = [c for c in autos if c['result'] not in (FILA, BUSCANDO)][:3]
    return len(feitas) == 3 and all(c['result'] == INCERTO for c in feitas)


def no_acervo(site, resultados, indexadores, saude):
    """Decide se o título realmente não é encontrado, pela busca do Radarr ou do Sonarr.

    Devolve (resultado, motivo). None no resultado quer dizer "não encontrado": pode seguir para o pedido.
    Silêncio não é prova: o site precisa estar na busca e sem falha recente."""
    serve = [r for r in resultados if not r.get('rejected')]
    if serve:
        return EXISTE, f'Dá para baixar agora: {serve[0]["title"]} ({serve[0].get("indexer", "?")})'
    marca = INDEXADOR[site]
    meus = [i for i in indexadores if marca in norma(i['name']) and i.get('enableInteractiveSearch')]
    if not meus:
        return INCERTO, 'Este site não está na busca do Radarr ou do Sonarr'
    for h in saude:
        texto = norma(h.get('message', ''))
        if h.get('source', '').startswith('Indexer') and (any(norma(i['name']) in texto for i in meus) or 'allindexers' in texto or 'noindexers' in texto):
            if site in CONFERE_NO_SITE:
                return None, SEM_BUSCA
            return INCERTO, 'O Radarr ou o Sonarr não está conseguindo buscar neste site agora. Tente de novo mais tarde'
    aqui = [r for r in resultados if marca in norma(r.get('indexer', ''))]
    if aqui:
        por_que = '; '.join(dict.fromkeys(m for r in aqui for m in r.get('rejections', [])))[:160]
        return EXISTE, f'Já está no site, mas foi recusado pelas suas regras: {por_que or "sem motivo informado"}'
    return None, ''


# ---------- publicar
PUBLICANDO, PUBLICADO, RECUSADO, DUVIDA = 'Publicando', 'Publicado', 'Não publicado', 'Envio não confirmado'
PADRAO_DIA, MAXIMO_DIA = 1, 10    # pedidos automáticos por site a cada 24 horas; o botão não entra na conta
CATEGORIAS = {
    'Filmes': [r'^(filmes?|movies?)$', r'filme|movie'],
    'Doramas': [r'dorama|k-?drama', r'^(s[ée]ries?|tv|tv shows?)$', r's[ée]rie|\btv\b'],
    'Desenhos': [r'desenho|anima[çt]|cartoon', r'^(s[ée]ries?|tv|tv shows?)$', r's[ée]rie|\btv\b'],
    'Programas de TV': [r'programas? de tv|tv ?shows?', r'^(s[ée]ries?|tv|tv shows?)$', r's[ée]rie|\btv\b'],
    'Séries': [r'^(s[ée]ries?|tv|tv shows?)$', r's[ée]rie|\btv\b'],
}
LIMITE = re.compile(r'[^.\n]*\b(?:m[áa]ximo|limite|at[ée]|maximum|limit|max)\b[^.\n]{0,40}?\b(\d{1,3})\s+(?:pedidos|requests|solicita)[^.\n]*', re.I)


def campos(x, texto):
    """Valores do formulário de pedido, a partir do item do Radarr ou do Sonarr."""
    filme = x['app'] == 'radarr'
    nome = com_ano(x)
    ep = 0
    if not filme:
        ep = x['episodes'][0] if len(x['episodes']) == 1 else 0    # 0 é o pacote da temporada
        nome += f" S{x['season']:02d}" + (f'E{ep:02d}' if ep else '')
    # "Programas" nos sites é software: a categoria só serve se abrir os campos de filme ou de temporada.
    categorias = CATEGORIAS.get(x['category'], CATEGORIAS['Séries'])
    if not filme and 'Anime' in (x.get('genres') or []):
        categorias = [r'^animes?$'] + categorias
    so = lambda v: re.sub(r'\D', '', str(v or '')).lstrip('0')
    return dict(nome=nome[:180], filme=filme, temporada=x['season'], episodio=ep, texto=texto, categorias=categorias,
                tmdb=so(x.get('tmdb')), tvdb='' if filme else so(x.get('tvdb')), imdb=so(x.get('imdb')))


def ler_limite(texto):
    """(limite de pedidos abertos, frase do site). Frase por dia ou semana não é limite de abertos."""
    for m in LIMITE.finditer(texto or ''):
        frase = ' '.join(m[0].split())[:160]
        return (None if re.search(r'\b(dia|di[áa]rio|semana|m[êe]s|day|daily|week|month)', frase, re.I) else int(m[1])), frase
    return None, ''


def cabe(info, limite):
    """Motivo para não publicar neste site agora, ou ''."""
    if not info or not info.get('at'):
        return 'Ainda não li o custo neste site'
    if not info.get('publica'):
        return info.get('motivo') or 'Não reconheço o formulário deste site'
    if 'tipos' not in info:
        return 'Falta testar o formulário deste site, sem enviar'
    if not info.get('custo'):
        return 'O site não mostra o custo do pedido'
    if limite and info.get('abertos') is not None and info['abertos'] >= limite:
        return f'Limite de pedidos abertos atingido ({info["abertos"]} de {limite})'
    if info.get('saldo') is not None and info['saldo'] < info['custo']:
        return 'Pontos insuficientes'
    return ''


def aceita(info, item):
    """O ensaio feito em cada site diz se o app consegue preencher o pedido de filme, de série ou dos dois."""
    tipos = (info or {}).get('tipos')
    return tipos is None or item['app'] in tipos


def nao_aceita(item):
    return 'O teste do formulário de ' + ('filmes' if item['app'] == 'radarr' else 'séries') + ' não passou neste site'


def feitos_hoje(checks, site, agora):
    """Pedidos automáticos enviados neste site em 24 horas. Envio sem confirmação também conta."""
    return sum(bool(c.get('auto')) and c['site'] == site and agora - (c.get('clicou') or 0) < 86400 for c in checks)


def publicacao_travada(checks, site):
    """Um envio sem confirmação, ou dois recusados seguidos: publicar de novo sozinho poderia repetir o erro."""
    t = sorted((c for c in checks if c['site'] == site and c.get('tentou')), key=lambda c: -c['tentou'])
    return bool(t) and (t[0]['result'] == DUVIDA and not (t[0].get('sent') or t[0].get('descartado')) or len(t) > 1 and all(c['result'] == RECUSADO for c in t[:2]))
