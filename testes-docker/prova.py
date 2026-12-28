"""Usa o pacote como uma pessoa usaria: senha do registro, painel, conexões, login no site pela janela, leitura e reinício."""
import base64, hashlib, json, os, re, subprocess, sys, time, urllib.parse, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

AQUI = Path(__file__).resolve().parent
TMP, FOTOS = AQUI / 'tmp', AQUI / 'fotos'
FOTOS.mkdir(exist_ok=True)
COMPOSE = ['docker', 'compose', '-f', str(AQUI.parent / 'docker-compose.yml'), '-f', str(AQUI / 'compose.yml'), '--project-directory', str(AQUI.parent)]
# Pelo endereço de rede, como quem instala em um NAS e abre em outro computador.
IP = subprocess.run(['hostname', '-I'], capture_output=True, text=True, check=True).stdout.split()[0]
URL = f'http://{IP}:8796'
SITE = 'site-teste.example'


def rodar(*a):
    r = subprocess.run([*COMPOSE, *a], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f'{a[:4]}: {r.stdout[-500:]} {r.stderr[-500:]}')
    return r.stdout


def ate(o_que, func, limite=120):
    fim, ultimo = time.time() + limite, None
    while time.time() < fim:
        try:
            if r := func():
                print('ok:', o_que, flush=True)
                return r
        except Exception as e:
            ultimo = e
        time.sleep(1)
    raise SystemExit(f'FALHOU: {o_que} ({ultimo!r})')


def confere(o_que, certo):
    if not certo:
        raise SystemExit('FALHOU: ' + o_que)
    print('ok:', o_que, flush=True)


def dentro(cmd, servico='tracker-watch'):
    return rodar('exec', '-T', servico, 'sh', '-c', cmd)


def bencode(v):
    if isinstance(v, int): return b'i%de' % v
    if isinstance(v, str): v = v.encode()
    if isinstance(v, bytes): return b'%d:%s' % (len(v), v)
    if isinstance(v, list): return b'l' + b''.join(map(bencode, v)) + b'e'
    return b'd' + b''.join(bencode(k) + bencode(v[k]) for k in sorted(v)) + b'e'


ate('painel responde', lambda: urllib.request.urlopen(URL + '/saude', timeout=3).status == 200)
senha = ate('senha no registro', lambda: re.search(r'senha do painel é\s+(\S+)', rodar('logs', 'tracker-watch')))[1]
chave = lambda a: ate('chave do ' + a, lambda: re.search('<ApiKey>(\\w+)<', dentro('cat /config/config.xml', a)))[1]
chaves = {a: chave(a) for a in ('radarr', 'sonarr')}
senha_qbit = ate('senha do qBittorrent', lambda: re.search(r'temporary password is provided for this session: (\S+)', rodar('logs', 'qbittorrent')))[1]

# Um torrent privado feito aqui, com o arquivo já no disco e parado, como num reseed.
dados = os.urandom(300_000)
P = 65536
info = dict(name='Arquivo de Teste 2026.bin', length=len(dados), private=1, pieces=b''.join(hashlib.sha1(dados[i:i + P]).digest() for i in range(0, len(dados), P)))
info['piece length'] = P
torrent = bencode(dict(announce=f'https://{SITE}/announce', info=info))
hash_ = hashlib.sha1(bencode(info)).hexdigest()
subprocess.run([*COMPOSE, 'exec', '-T', '-u', '1234:1234', 'qbittorrent', 'sh', '-c', 'cat > "/data/Arquivo de Teste 2026.bin"'], input=dados, check=True)
subprocess.run([*COMPOSE, 'exec', '-T', 'qbittorrent', 'sh', '-c', 'cat > /tmp/t.torrent'], input=torrent, check=True)
dentro(f"""curl -sf -c /tmp/c -H 'Referer: http://localhost:8080' --data-urlencode 'username=admin' --data-urlencode 'password={senha_qbit}' http://localhost:8080/api/v2/auth/login
curl -sf -b /tmp/c -H 'Referer: http://localhost:8080' -F torrents=@/tmp/t.torrent -F savepath=/data -F stopped=true -F paused=true http://localhost:8080/api/v2/torrents/add""", 'qbittorrent')

with sync_playwright() as p:
    nav = p.chromium.launch()
    ctx = nav.new_context(viewport=dict(width=1280, height=960), locale='pt-BR')
    pg = ctx.new_page()
    erros = []
    pg.on('pageerror', lambda e: erros.append(str(e)))
    pg.goto(URL)
    confere(f'painel aberto pela rede, sem HTTPS ({IP})', not pg.evaluate('isSecureContext'))
    pg.screenshot(path=FOTOS / '1-entrada.png')
    pg.fill('#senha', 'errada-errada'); pg.click('button[type=submit]')
    pg.get_by_text('Senha incorreta.').wait_for()
    pg.fill('#senha', senha); pg.click('button[type=submit]')
    pg.locator('meta[name=review]').wait_for(state='attached')
    print('ok: senha errada recusada e senha certa aceita')

    def agir(**k):
        r = pg.evaluate("""async d => {const r = await fetch('/action', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Review': document.querySelector('meta[name=review]').content}, body: JSON.stringify(d)});return await r.json()}""", k)
        if not r.get('ok'):
            raise RuntimeError(r)
        return r

    estado = lambda: pg.evaluate("async () => (await fetch('/state')).json()")
    ler_site = lambda: estado()['sites'][SITE]
    for a, porta in (('radarr', 7878), ('sonarr', 8989)):
        ate('conexão com o ' + a, lambda: print(agir(action='cfg-conexao', app=a, valores=dict(url=f'http://{a}:{porta}', manual=True, chave=chaves[a]))['frase']) or True, 60)
    print(agir(action='cfg-conexao', app='qbittorrent', valores=dict(url='http://qbittorrent:8080', manual=True, usuario='admin', senha=senha_qbit, conteiner='qbittorrent'))['frase'])
    agir(action='cfg-tracker', valores=dict(nome='Site de Teste', endereco=SITE, sistema='auto', pedidos='nao', historico='nada'))
    agir(action='refresh')
    lido = lambda: (s := estado())['qtime'] and not s['qerror'] and s['pending'].get('at') and not s['pending'].get('error')
    try:
        ate('leitura do qBittorrent, do Radarr e do Sonarr sem erro', lido, 60)
    except SystemExit:
        s = estado()
        print('estado:', json.dumps({k: s.get(k) for k in ('qtime', 'qerror', 'pending', 'ciclo', 'ciclo_erro', 'busy', 'falhas', 'eventos', 'agora')}, ensure_ascii=False))
        print('arquivos:', dentro('ls -ln /config; head -c 300 /config/torrents.json; echo; head -c 300 /config/pending.json; date +%s'))
        raise
    ate('torrent do site reconhecido como possível reseed', lambda: [r['site'] for r in estado()['reseeds']] == [SITE] or agir(action='refresh') is None, 60)
    agir(action='reseed', alvo=hash_)
    ate('arquivo conferido e semeando', lambda: '100% conferido, semeando' in (estado()['reseeds'] or [{}])[0].get('resultado', '') or any('semeando' in e.get('texto', '') for e in estado()['eventos']), 90)

    # Login no site, pela janela dentro do navegador.
    pg.reload()
    pg.wait_for_timeout(1500)
    pg.screenshot(path=FOTOS / '2-painel.png', full_page=True)
    agir(action='login', site=SITE)
    j = ctx.new_page()
    j.on('pageerror', lambda e: erros.append(str(e)))
    j.goto(URL + '/tela')
    j.locator('#tela canvas').wait_for()
    j.wait_for_timeout(12000)
    j.screenshot(path=FOTOS / '3-janela.jpg', type='jpeg', quality=40)

    def digitar(t):
        j.fill('#texto', t); j.click('#colar button'); j.wait_for_timeout(1500)

    # Posições na janela de 1280 x 960: usuário, senha, Entrar e, no alto, Confirmar sessão.
    j.mouse.click(200, 265)
    digitar('teste')
    j.mouse.click(200, 322)
    digitar('Senha-çã#1')
    j.screenshot(path=FOTOS / '4-digitado.jpg', type='jpeg', quality=40)
    j.mouse.click(116, 380)
    j.wait_for_timeout(5000)
    j.screenshot(path=FOTOS / '5-dentro-do-site.jpg', type='jpeg', quality=40)
    j.mouse.click(1012, 117)
    j.wait_for_timeout(2500)
    j.screenshot(path=FOTOS / '6-depois.jpg', type='jpeg', quality=40)
    try:
        # Sem a senha, a janela não abre nem para quem está na rede.
        fora = nav.new_context()
        for x in ('/tela/ws', '/novnc/core/rfb.js', '/state'):
            confere(x + ' recusado sem senha', fora.request.get(URL + x).status == 401)
        ate('sessão confirmada', lambda: ler_site().get('status') == 'Conectado', 30)
    except SystemExit:
        for n in ('3-janela', '4-digitado', '5-dentro-do-site', '6-depois'):    # só o site de mentira aparece aqui
            print('IMAGEM', n, base64.b64encode((FOTOS / (n + '.jpg')).read_bytes()).decode())
        raise
    ate('mensagens lidas', lambda: any('Bem-vindo' in m['title'] for m in ler_site().get('messages', [])), 120)
    confere('sistema do site descoberto', ler_site()['sistema'] == 'unit3d')
    print('leitura:', ler_site().get('status'), ler_site().get('failed'))
    confere('todas as páginas lidas', ler_site()['status'] == 'Conectado')

    rel = pg.evaluate("async () => (await fetch('/diagnostico')).text()")
    print(rel)
    for x in (SITE, 'Site de Teste', 'Arquivo de Teste', senha, senha_qbit, *chaves.values()):
        confere('relatório sem dado pessoal', x not in rel)
    confere('banco do Prowlarr aberto só para leitura', 'Banco do Prowlarr: aberto' in rel)

    confere('arquivos do usuário certo', set(dentro('find /config -printf "%U:%G\\n"').split()) == {'1234:1234'})
    confere('programa sem root', set(dentro("for p in /proc/[0-9]*; do tr '\\0' ' ' < $p/cmdline 2>/dev/null | grep -q '^python3 /app/server' && stat -c %u $p; done; true").split()) == {'1234'})
    confere('Prowlarr não pode ser alterado', 'nao' in dentro('touch /programas/config/prowlarr/x 2>/dev/null && echo sim || echo nao'))
    confere('senhas fora do registro', senha_qbit not in rodar('logs', 'tracker-watch') and chaves['radarr'] not in rodar('logs', 'tracker-watch'))

    # Reiniciar e recriar o contêiner não perde nada.
    lido = ler_site()['checked']
    inicio = time.time()
    rodar('up', '-d', '--no-build', '--force-recreate', '--no-deps', 'tracker-watch')
    print(f'recriado em {time.time() - inicio:.0f} s')
    ate('painel voltou', lambda: urllib.request.urlopen(URL + '/saude', timeout=3).status == 200)
    pg.reload()
    pg.locator('meta[name=review]').wait_for(state='attached')
    confere('nenhuma senha nova', 'senha do painel é' not in rodar('logs', 'tracker-watch'))
    agir(action='collect', site=SITE)
    ate('site lido de novo com o login guardado', lambda: (d := ler_site())['checked'] > lido and not d['busy'], 120)
    confere('continua conectado', ler_site()['status'] == 'Conectado')
    pg.wait_for_timeout(1500)
    pg.screenshot(path=FOTOS / '7-painel-depois.png', full_page=True)
    confere('nenhum erro nas páginas', not erros or print(erros))
    nav.close()
print('Tudo certo.')
