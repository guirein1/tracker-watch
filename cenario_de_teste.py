"""Configuração usada só nos testes: cinco sites, com pedidos ligados. Quem instala começa sem nenhum."""
import os, tempfile
os.environ['TRACKERWATCH_DADOS'] = tempfile.mkdtemp()    # os testes nunca leem nem gravam os dados de verdade
os.environ.pop('TRACKERWATCH_DOCKER', None)
import config as cfg

de_fabrica = cfg.inicial


def inicial():
    d = de_fabrica()
    marca = {'capybarabr.com': 'capybara', 'samaritano.cc': 'samaritano', 'amigos-share.club': 'amigos'}
    for c in cfg.CONHECIDOS:
        h = c['endereco']
        d['trackers'].append(cfg._t(h, c['nome'], c['sistema'], historico=c.get('historico', 'nada'), cloudflare=c.get('cloudflare', False),
                                    pedidos='sozinho' if h in marca else 'nao', indexador=marca.get(h, ''), prowlarr={'capybarabr.com': 'capybarabr', 'samaritano.cc': 'samaritano'}.get(h, '')))
    for a in d['conexoes'].values():
        a['manual'] = False
    d['pastas'].update(base='/srv/media-stack', discos='/mnt/')
    d['titulos']['perfis_original'] = [10, 11, 12]
    return d


cfg.inicial = inicial
