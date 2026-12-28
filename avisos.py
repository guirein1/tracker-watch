"""Avisos no celular pelo ntfy (https://ntfy.sh). Só funciona depois de ligado em Ajustes.

O texto passa por um serviço externo: por isso nunca leva nome de site, filme, série ou torrent."""
import re, secrets
import config as cfg    # servidor, horários e espera são configurados pela tela


def novo_topico():
    """O nome do canal funciona como senha: quem souber lê os avisos."""
    return 'tw-' + re.sub('[^A-Za-z0-9]', '', secrets.token_urlsafe(24))[:24]


def pendencias(e):
    """O que merece interromper alguém, a partir do estado do painel."""
    p = {}
    for site, d in e['sites'].items():
        ajuda = d.get('agenda', {}).get('ajuda')
        if ajuda == 'login':
            p['login:' + site] = 'Um site pediu login de novo.'
        elif ajuda == 'falha':
            p['falha:' + site] = 'Um site não responde há várias tentativas.'
    for v, d in e['discos'].items():
        p['disco:' + v] = 'Um disco parece fora do ar.' if d['estado'] == 'fora' else 'Um disco voltou e há torrents para retomar.'
    n = sum(not d['semeando'] for d in e['hr'])
    if n:
        p['hr'] = 'Há torrents que devem seed e não estão semeando.'
    return p


def quieto(hora):
    ini, fim = cfg.aviso('silencio_de'), cfg.aviso('silencio_ate')
    return ini <= hora < fim if ini <= fim else hora >= ini or hora < fim


def decidir(pend, memoria, agora, hora):
    """Devolve (frases para enviar, memória nova). A memória guarda desde quando e o último aviso de cada item."""
    nova, enviar = {}, []
    confirmar, repetir = cfg.aviso('confirmar_min') * 60, cfg.aviso('repetir_h') * 3600
    for k, frase in pend.items():
        m = dict(memoria.get(k) or {})
        m.setdefault('desde', agora)
        m['visto'] = agora
        if agora - m['desde'] >= confirmar and not m.get('aberto') and ('avisado' not in m or agora - m['avisado'] >= repetir) and not quieto(hora):
            m.update(avisado=agora, aberto=True)
            enviar.append(frase)
        nova[k] = m
    for k, m in memoria.items():
        # Resolvido: esquece o início, mas lembra do último aviso para não repetir se oscilar.
        if k not in nova and 'avisado' in m and agora - m['avisado'] < repetir:
            nova[k] = {'avisado': m['avisado']}
    return list(dict.fromkeys(enviar)), nova


def resumo(e):
    prontos = sum(c['result'] == 'Sem correspondência' and not c.get('approved') for c in e['checks'])
    partes = []
    n = len(pendencias(e))
    partes.append('Nada urgente.' if not n else '1 problema precisa de você.' if n == 1 else f'{n} problemas precisam de você.')
    if prontos:
        partes.append('1 pedido pronto para revisar.' if prontos == 1 else f'{prontos} pedidos prontos para revisar.')
    cumprindo = sum(d['semeando'] for d in e['hr'])
    if cumprindo:
        partes.append('1 torrent cumprindo H&R.' if cumprindo == 1 else f'{cumprindo} torrents cumprindo H&R.')
    return ' '.join(partes)


def enviar(requests, topico, texto, endereco):
    r = requests.post(cfg.aviso('servidor'), json=dict(topic=topico, title='Tracker Watch', message=texto, **({'click': endereco} if endereco else {})), timeout=15)
    r.raise_for_status()
