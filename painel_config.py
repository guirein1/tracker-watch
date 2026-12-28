"""O lado do painel das telas de configuração: o que vai para a tela, os testes e as ações "cfg-...".

As regras e o arquivo ficam em config.py. Daqui nunca sai chave nem senha: só se existe uma guardada."""
import collections, json, shutil, sqlite3, urllib.error, urllib.parse
import requests
import client, config as cfg, leitura, seeds

SEM_LEITURA = 'O app não sabe ler este site. Ele acompanha os torrents pelo qBittorrent, com a regra de H&R. Ler mensagens ou fazer pedidos exige um módulo próprio.'


def para_tela(api, ler):
    """`api` e `ler` vêm do data.py. Uma fonte fora do ar não impede abrir a tela."""
    d, regras = cfg.dados(), cfg.ler_regras()
    try:
        perfis = [dict(id=p['id'], nome=p['name']) for p in api('sonarr', 'qualityprofile', espera=6)]
    except Exception:
        perfis = None
    try:
        sugestoes = cfg.sugestoes()
    except Exception:
        sugestoes = []
    guardados = cfg.segredos()
    geral = None
    if regras:
        geral = dict({k: regras['padrao_privado'].get(k) for k in cfg.CAMPOS_REGRA}, sem_hr=bool(regras['padrao_privado'].get('sem_hr')),
                     inclui_limiar=bool(regras['padrao_privado'].get('inclui_limiar')), margem_horas=regras.get('margem_horas', 0))
    return dict(
        trackers=[dict({k: v for k, v in t.items() if k != 'prowlarr'}, regra=cfg.regra_do(t['dominio'], regras) if regras else None) for t in d['trackers']],
        sugestoes=sugestoes, sistemas=cfg.SISTEMAS, com_pedidos=cfg.COM_PEDIDOS, legiveis=cfg.LEGIVEIS, sem_leitura=SEM_LEITURA,
        conexoes={a: dict(c, nome=cfg.APPS[a], guardada=bool(guardados.get(a)), usuario=(guardados.get(a) or {}).get('username', '') if a == 'qbittorrent' else '') for a, c in d['conexoes'].items() if a in cfg.APPS},
        pastas=d['pastas'], limites={k: dict(valor=d['limites'][k], padrao=p, min=a, max=b) for k, (p, a, b) in cfg.LIMITES.items()},
        avisos=d['avisos'], titulos=d['titulos'], perfis=perfis, geral=geral, problema=cfg.problema)


# ---------- testes. Só leem
def explicar(e):
    """Motivo curto, sem endereço completo nem chave."""
    if isinstance(e, cfg.SemChave):
        return str(e)
    if isinstance(e, sqlite3.Error):
        return 'não consegui abrir o banco do Prowlarr na pasta dos programas'
    codigo = e.code if isinstance(e, urllib.error.HTTPError) else getattr(getattr(e, 'response', None), 'status_code', None)
    if codigo in (401, 403):
        return 'a chave ou a senha não foi aceita'
    if codigo:
        return f'respondeu com erro {codigo}'
    if isinstance(e, requests.exceptions.SSLError):
        return 'o certificado de segurança não é válido'
    if isinstance(e, (requests.Timeout, TimeoutError)):
        return 'demorou demais para responder'
    if isinstance(e, (requests.ConnectionError, urllib.error.URLError, ConnectionError)):
        return 'não há nada respondendo neste endereço'
    if isinstance(e, ValueError):
        return 'a resposta não é a esperada. Confira o endereço'
    return type(e).__name__


def testar_conexao(app, nova, segredo):
    """Frase de sucesso, ou ValueError com o motivo."""
    nome = cfg.APPS[app]
    try:
        if app == 'qbittorrent':
            q = client.qlist(nova['url'], segredo or cfg.login_do_radarr())
            versao = q('app/version').read(100).decode('utf-8', 'replace').strip()
            total = len(json.load(q('torrents/info')))
            frase = f'{nome} {versao} respondeu, com {total} torrents.'
            if cfg.DOCKER:
                return frase
            try:
                r = seeds.docker('inspect', '--format', '{{.State.Running}}', nova['conteiner'], timeout=10)
                if r.returncode or r.stdout.strip() != 'true':
                    frase += f' Atenção: não encontrei o contêiner {nova["conteiner"]} em execução. Reiniciar o qBittorrent pelo app não vai funcionar.'
            except Exception:
                frase += ' Não consegui conferir o contêiner.'
            return frase
        r = requests.get(nova['url'] + '/api/v3/system/status', headers={'X-Api-Key': segredo or cfg.chave_do_arquivo(app)}, timeout=10)
        r.raise_for_status()
        d = r.json()
        if d.get('appName', nome) != nome:
            raise ValueError(f'Neste endereço responde o {d["appName"]}, não o {nome}.')
        return f'{nome} {d.get("version", "")} respondeu.'
    except ValueError as e:
        if str(e).startswith('Neste endereço'):
            raise
        raise ValueError(f'{nome}: {explicar(e)}.') from None
    except Exception as e:
        raise ValueError(f'{nome}: {explicar(e)}.') from None


def _site_responde(endereco):
    link = f'https://{endereco}/'
    for _ in range(4):
        with requests.get(link, timeout=12, allow_redirects=False, stream=True, headers={'User-Agent': 'tracker-watch/1.0'}) as r:
            if r.is_redirect or r.is_permanent_redirect:
                link = urllib.parse.urljoin(link, r.headers.get('Location', ''))
                u = urllib.parse.urlsplit(link)
                if u.hostname != endereco:
                    return False, f'O site leva para {u.hostname}. Se esse for o endereço certo, troque em Editar'
                if u.scheme != 'https':
                    return False, 'O site leva para uma página sem HTTPS'
                continue
            if r.status_code in (403, 429, 503):
                return None, 'Responde, mas com verificação de segurança ou bloqueio. O login na janela mostra se dá para entrar'
            return (True, 'Responde') if r.status_code < 400 else (False, f'Responde com erro {r.status_code}')
    return False, 'O site fica redirecionando sem parar'


def testar_tracker(dominio, api, ler):
    """[{nome, ok, texto}]. ok: True, False ou None (não impede o uso, mas vale saber)."""
    t = cfg.tracker(dominio)
    if not t:
        raise ValueError('Este tracker não existe mais. Atualize a página.')
    saida = []

    def passo(nome, func):
        try:
            ok, texto = func()
        except Exception as e:
            ok, texto = False, 'Não consegui conferir: ' + explicar(e)
        saida.append(dict(nome=nome, ok=ok, texto=texto))

    def leitura_do_site():
        d = ler(dominio + '.json', {})
        if t['sistema'] == 'outro':
            return None, SEM_LEITURA
        if not d.get('status') or t['sistema'] == 'auto':
            return None, 'Falta entrar no site. Use o botão Entrar'
        if not t['ler']:
            return None, 'A leitura está pausada'
        if d['status'] == 'Conectado':
            return True, 'Todas as páginas foram lidas na última vez' if d.get('at') else 'Login confirmado. A primeira leitura ainda não terminou'
        if d['status'] == 'Consulta parcial':
            return None, 'Não consegui ler: ' + ', '.join(dict.fromkeys(d.get('failed', []))) + '. Se continuar assim, o sistema escolhido pode não ser o deste site'
        return False, d['status']

    def torrents():
        conta = collections.Counter(cfg.site_de((urllib.parse.urlsplit(x.get('tracker') or '').hostname or '').lower()) for x in json.load(client.qlist()('torrents/info')))
        n = conta[dominio]
        return (True, f'{n} torrent' + ('s' if n > 1 else '') + ' deste site') if n else (None, 'Nenhum torrent deste site anunciando agora. Se você tem algum, confira os endereços de anúncio')

    def regra():
        r = cfg.regra_do(dominio)
        if not r:
            return False, 'Não encontrei o arquivo de regras de H&R'
        horas = 'sem H&R' if r['sem_hr'] else f'{r["min_seed_horas"]:g} horas'
        return (True, 'Regra própria: ' + horas) if r['propria'] else (None, f'Usando a regra geral: {horas}. Confira a regra do site')

    def prowlarr():
        i = cfg.no_prowlarr(dominio, cfg.indexadores_prowlarr())
        if not i:
            return None, 'Este site não está ligado no Prowlarr. Sem ele, não dá para procurar versões novas de torrents removidos'
        return (True, i['nome'] + ', com chave de API') if i['chave'] else (None, i['nome'] + ' está lá, mas sem chave de API do site')

    def indexador():
        m = cfg.marca(dominio)
        faltam = [cfg.APPS[a] for a in ('radarr', 'sonarr') if not any(m in cfg.norma(i['name']) and i.get('enableInteractiveSearch') for i in api(a, 'indexer', espera=10))]
        return (False, 'Não achei este site nos indexadores do ' + ' e do '.join(faltam) + '. Confira o campo Nome no Radarr e no Sonarr') if faltam else (True, 'Encontrado nos dois')

    passo('Endereço', lambda: _site_responde(t['endereco']))
    passo('Leitura', leitura_do_site)
    passo('qBittorrent', torrents)
    passo('Regra de H&R', regra)
    if t['sistema'] == 'unit3d':
        passo('Prowlarr', prowlarr)
    if t['pedidos'] != 'nao':
        passo('Radarr e Sonarr', indexador)
    return saida


# ---------- ações
def operar(req, s):
    """`s` é o módulo server. Devolve o que a tela precisa mostrar, ou levanta ValueError."""
    act, v = req['action'][4:], req.get('valores')
    if v is not None and not isinstance(v, dict):
        raise ValueError('Dados inválidos.')
    v, site = v or {}, req.get('site')
    if act == 'tracker':
        with s.gate:
            if site and site in s.active:
                raise ValueError('O site está em uso agora. Tente de novo em um minuto.')
            antes = cfg.tracker(site) if site else None
            dominio = cfg.salvar_tracker(v, site or None)
            t = cfg.tracker(dominio)
            if antes and (antes['endereco'], antes['sistema']) != (t['endereco'], t['sistema']):
                esquecer_leitura(s, dominio, antes['endereco'] != t['endereco'])
        s.anotar(('Editei' if antes else 'Adicionei') + f' o tracker {t["nome"]}', dominio)
        s.acervo['proxima'] = 0
        return dict(site=dominio)
    if act == 'remover-tracker':
        nome = cfg.sites.get(site)
        with s.gate:
            if site in s.active:
                raise ValueError('O site está em uso agora. Tente de novo em um minuto.')
            cfg.remover_tracker(site)
            esquecer_leitura(s, site, True)
            if v.get('login') is True:
                shutil.rmtree(s.HOME / 'profiles' / site, ignore_errors=True)
        s.anotar(f'Removi o tracker {nome}' + (' e o login salvo' if v.get('login') is True else ''))
        s.acervo['proxima'] = 0
        return {}
    if act == 'testar-tracker':
        return dict(passos=testar_tracker(site, s.api, s.read))
    if act == 'regra':
        cfg.salvar_regra(site, v)
        s.acervo['proxima'] = 0
        return {}
    if act in ('conexao', 'testar-conexao'):
        app = req.get('app')
        nova, segredo = cfg.conferir_conexao(app, v)
        frase = testar_conexao(app, nova, segredo)
        if act == 'conexao':
            cfg.salvar_conexao(app, nova, segredo)
            s.acervo['proxima'] = 0
        return dict(frase=frase)
    if act in ('pastas', 'titulos', 'limites', 'avisos'):
        getattr(cfg, 'salvar_' + act)(v)
        if act in ('pastas', 'titulos'):
            s.acervo['proxima'] = 0
        return {}
    raise ValueError('Ação inválida')


def esquecer_leitura(s, site, tudo):
    """Endereço novo pede login de novo. Sistema novo só pede outra leitura."""
    agenda = s.read('agenda.json', {})
    agenda.pop(site, None)
    s.save('agenda.json', agenda)
    arq = s.HOME / (site + '.json')
    if tudo:
        arq.unlink(missing_ok=True)
    elif arq.exists():
        d = s.read(site + '.json', {})
        s.save(site + '.json', {k: d[k] for k in ('status', 'prefix', 'sistema', 'checked') if k in d})
