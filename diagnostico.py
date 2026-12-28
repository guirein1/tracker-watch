"""Relatório para colar em um chamado. Nada é enviado sozinho.

É montado com uma lista fechada de campos: números, versões e nomes de erro escritos aqui. Nenhum texto vindo dos
sites, dos programas ou da configuração entra, para não vazar título, endereço, usuário, chave ou nome de tracker."""
import builtins, json, os, platform, re, sqlite3

import requests

import config as cfg

ESTADOS = {'Conectado': 'conectado', 'Consulta parcial': 'leitura parcial', 'Sessão expirada': 'pediu login', 'O site não respondeu': 'não respondeu',
           'Falha ao abrir ou consultar o site': 'falha ao abrir', 'Perfil indisponível': 'perfil não encontrado', 'Sem sessão': 'sem login'}
SECOES = ('Mensagens', 'Notificações', 'Pré-avisos', 'Risco', 'H&R', 'Histórico de seed', 'Histórico de pré-avisos')

ERROS = {n for m in (builtins, requests.exceptions, sqlite3, json) for n, v in vars(m).items() if isinstance(v, type) and issubclass(v, Exception)}


def erro(v):
    """Só o nome de um erro conhecido; qualquer outro texto poderia ter algo pessoal."""
    return v if isinstance(v, str) and v in ERROS else 'de outro tipo'


def faixa(n):
    return next((f'{a} a {b}' if a else 'nenhum' for a, b in ((0, 0), (1, 10), (11, 100), (101, 500), (501, 2000)) if n <= b), 'mais de 2000')


def versao(func):
    try:
        v = str(func())
    except Exception as e:
        return 'não respondeu (' + erro(type(e).__name__) + ')'
    return v if re.fullmatch(r'v?[0-9][0-9.]{0,20}(?:-?(?:alpha|beta|rc)\d*)?', v) else 'versão não reconhecida'


def montar(s):
    linhas = [f'Tracker Watch {cfg.VERSAO}, ' + ('Docker' if cfg.DOCKER else 'sem Docker'), f'Python {platform.python_version()}, {platform.system()} {platform.machine()}',
              f'Janela de login no navegador: {"sim" if s.acesso.TEM_TELA else "não"}']
    for a in ('radarr', 'sonarr'):
        linhas.append(f'{cfg.APPS[a]}: ' + versao(lambda: s.api(a, 'system/status', espera=8)['version']))
    linhas.append('qBittorrent: ' + versao(lambda: s.qlist()('app/version').read(60).decode()))
    try:
        n = len(cfg.indexadores_prowlarr())
        linhas.append('Banco do Prowlarr: aberto, indexadores: ' + faixa(n))
    except Exception as e:
        linhas.append(f'Banco do Prowlarr: não abriu ({erro(type(e).__name__)})')
    linhas.append('Pasta de torrents do qBittorrent: ' + ('encontrada' if s.pasta_bt().is_dir() else 'não encontrada'))
    linhas.append(f'Pasta dos arquivos: ' + ('encontrada' if os.path.isdir(cfg.dados()['pastas']['discos']) else 'não encontrada'))
    t, p = s.read('torrents.json', {}), s.read('pending.json', {})
    for nome, d in (('Leitura do qBittorrent', t), ('Leitura do Radarr e do Sonarr', p)):
        linhas.append(f'{nome}: ' + ('erro ' + erro(d['error']) if d.get('error') else 'ok' if d.get('at') else 'ainda não terminou'))
    linhas.append('Torrents com aviso: ' + faixa(len((t.get('data') or {}).get('alerts', []))))
    agenda = s.read('agenda.json', {})
    for i, k in enumerate(cfg.dados()['trackers'], 1):
        d = s.read(k['dominio'] + '.json', {})
        falhas = [x for x in SECOES if x in (d.get('failed') or [])]
        n = agenda.get(k['dominio'], {}).get('falhas', 0)
        linhas.append(f'Tracker {i}: sistema {k["sistema"]}, {ESTADOS.get(d.get("status") or "Sem sessão", "outro estado")}' + (', Cloudflare' if k['cloudflare'] else '')
                      + (f', {n} falhas seguidas' if type(n) is int and n else '') + (', sem ler: ' + ', '.join(falhas) if falhas else ''))
    linhas.append('Ciclo automático: ' + ('erro ' + erro(s.vida['erro']) if s.vida['erro'] else 'ok'))
    linhas.append('Automações ligadas: ' + (', '.join(k for k, v in s.modos().items() if v == 'ligada') or 'nenhuma'))
    return '\n'.join(linhas)
