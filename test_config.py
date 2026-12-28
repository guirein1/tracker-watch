"""Configuração pela tela: migração, validação, segredos, regras de H&R e efeito no resto do app."""
import http.server, json, os, sqlite3, stat, tempfile, threading, time, unittest
from pathlib import Path
from unittest.mock import patch

import cenario_de_teste
import config as cfg
import data, leitura, painel_config, pedidos, seeds, server as s, trocas

NOVO = dict(nome='Novo', endereco='https://www.novo.example/login', sistema='unit3d', ler=True, pedidos='nao', historico='nada', cloudflare=False, anuncio=['tracker.outro.example'], indexador='')


class Config(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        for p in (patch.object(cfg, 'PASTA', self.dir), patch.object(cfg, '_dados', None), patch.object(cfg, 'problema', ''), patch.object(data, 'HOME', self.dir), patch.object(s, 'HOME', self.dir),
                  patch.object(s, 'active', {}), patch.object(s, 'acervo', dict(falhas=0, proxima=10**12)), patch.object(s, 'atualizar_acervo'), patch.object(s, 'cuidar_removidos'),
                  patch.object(s, 'registro', leitura.Registro(self.dir / 'eventos.db'))):
            p.start()
            self.addCleanup(p.stop)

    def op(self, acao, **k):
        return s.operate(dict(action='cfg-' + acao, **k))

    def hnr(self, bom=False):
        arq = self.dir / 'trackers.json'
        arq.write_bytes((b'\xef\xbb\xbf' if bom else b'') + json.dumps(dict(margem_horas=6, nota='minha', padrao_privado=dict(nome='Outro', min_seed_horas=168),
            trackers={'samaritano.cc': dict(nome='Sam', min_seed_horas=120, limiar_pct=10, extra='fica')})).encode())
        return arq


class Migracao(Config):
    def test_comeca_igual_ao_que_estava_no_codigo(self):
        self.assertEqual(dict(cfg.sites.items()), {'capybarabr.com': 'CapybaraBR', 'samaritano.cc': 'Samaritano', 'amigos-share.club': 'Amigos Share Club', 'dirtybytes.net': 'DirtyBytes', 'digitalcore.club': 'DigitalCore'})
        self.assertEqual(list(s.PEDIDOS), ['capybarabr.com', 'samaritano.cc', 'amigos-share.club'])
        self.assertEqual(cfg.com_pedidos('sozinho'), list(s.PEDIDOS))
        self.assertEqual(s.formularios(), {'capybarabr.com': 'https://capybarabr.com/requests/create', 'samaritano.cc': 'https://samaritano.cc/requests/create', 'amigos-share.club': 'https://amigos-share.club/pedidos'})
        self.assertEqual([cfg.marca(x) for x in s.PEDIDOS], ['capybara', 'samaritano', 'amigos'])
        self.assertEqual([cfg.url(a) for a in ('radarr', 'sonarr', 'qbittorrent')], ['http://127.0.0.1:7878', 'http://127.0.0.1:8989', 'http://127.0.0.1:8080'])
        self.assertEqual((cfg.base(), cfg.arquivo_regras()), (Path('/srv/media-stack'), self.dir / 'trackers.json'))
        self.assertEqual((trocas.minimo(), cfg.limite('certeza_h') * 3600, cfg.limite('leitura_min') * 60), (.5, 86400, leitura.INTERVALO))
        c = lambda p, q=1: cfg.categoria('sonarr', p, q)
        self.assertEqual([c('/mnt/a/Doramas/x'), c('/x', 11), c('/mnt/Programas de TV/x'), c('/a/Novos Desenhos Animados/x'), c('/a/x'), cfg.categoria('radarr', '/a/Doramas/x', 11)], ['Doramas', 'Doramas', 'Programas de TV', 'Desenhos', 'Séries', 'Filmes'])

    def test_arquivo_nasce_uma_vez_e_so_para_o_dono(self):
        cfg.garantir_arquivo()
        if os.name == 'posix':    # o Windows não tem estas permissões
            self.assertEqual(stat.S_IMODE((self.dir / 'config.json').stat().st_mode), 0o600)
        cfg.salvar_limites(dict(buscas_dia=7))
        cfg.garantir_arquivo()
        self.assertEqual(cfg.carregar()['limites']['buscas_dia'], 7)

    def test_arquivo_quebrado_usa_o_anterior(self):
        cfg.garantir_arquivo()
        cfg.salvar_limites(dict(buscas_dia=7))
        cfg.salvar_limites(dict(buscas_dia=8))
        (self.dir / 'config.json').write_text('{quebrado')
        self.assertEqual(cfg.carregar()['limites']['buscas_dia'], 7)
        self.assertIn('defeito', s.state()['config_problema'])
        cfg.salvar_limites(dict(buscas_dia=9))
        self.assertEqual((self.dir / 'config.quebrado.json').read_text(), '{quebrado')
        self.assertEqual((cfg.carregar()['limites']['buscas_dia'], cfg.problema), (9, ''))

    def test_versao_antiga_do_arquivo_ganha_o_que_falta(self):
        d = cfg.inicial()
        del d['limites'], d['trackers'][0]['cloudflare']
        (self.dir / 'config.json').write_text(json.dumps(d))
        self.assertEqual((cfg.carregar()['limites']['buscas_dia'], cfg.tracker('capybarabr.com')['cloudflare']), (4, False))


class Trackers(Config):
    def test_adicionar_editar_e_remover(self):
        d = self.op('tracker', valores=NOVO)['site']
        self.assertEqual((d, cfg.tracker(d)['endereco'], s.sites[d]), ('novo.example', 'www.novo.example', 'Novo'))
        self.assertEqual((cfg.site_de('x.tracker.outro.example'), cfg.site_de('announce.novo.example'), cfg.site_de('naonovo.example')), (d, d, 'naonovo.example'))
        s.save(d + '.json', dict(status='Conectado', at=5, messages=[], prefix='/users/a'))
        self.op('tracker', site=d, valores=dict(NOVO, nome='Outro nome'))
        self.assertEqual(s.read(d + '.json', {})['at'], 5)
        self.op('tracker', site=d, valores=dict(NOVO, sistema='caixa'))
        self.assertEqual(s.read(d + '.json', {}), dict(status='Conectado', prefix='/users/a'))
        self.op('tracker', site=d, valores=dict(NOVO, endereco='mudou.example'))
        self.assertEqual((s.state()['sites'][d]['status'], cfg.tracker(d)['endereco']), ('Sem sessão', 'mudou.example'))
        (self.dir / 'profiles' / d).mkdir(parents=True)
        self.op('remover-tracker', site=d, valores={})
        self.assertTrue((self.dir / 'profiles' / d).exists())
        self.assertNotIn(d, s.state()['sites'])
        self.assertRaises(ValueError, self.op, 'remover-tracker', site=d)
        self.op('tracker', valores=NOVO)
        self.op('remover-tracker', site=d, valores=dict(login=True))
        self.assertFalse((self.dir / 'profiles' / d).exists())

    def test_recusa(self):
        for ruim in (dict(endereco='http://novo.example'), dict(endereco='../../etc'), dict(endereco='127.0.0.1'), dict(endereco='novo.example:8080'), dict(endereco='formulario-a.example'), dict(endereco='https://a@novo.example'),
                     dict(endereco='samaritano.cc'), dict(endereco='x.samaritano.cc'), dict(anuncio=['samaritano.cc']), dict(nome=''), dict(nome='samaritano'), dict(sistema='x'), dict(pedidos='sim'), dict(anuncio='x'), dict(endereco=None)):
            with self.assertRaises(ValueError, msg=ruim):
                self.op('tracker', valores=dict(NOVO, **ruim))
        self.assertEqual(len(cfg.sites), 5)
        s.active['samaritano.cc'] = 'collect'
        self.assertRaises(ValueError, self.op, 'remover-tracker', site='samaritano.cc')
        self.assertRaises(ValueError, self.op, 'remover-tracker', site='../x')

    def test_editar_guarda_o_que_a_tela_nao_mostra(self):
        t = next(t for t in painel_config.para_tela(lambda *a, **k: [], s.read)['trackers'] if t['dominio'] == 'capybarabr.com')
        antes = cfg.tracker('capybarabr.com')
        self.op('tracker', site='capybarabr.com', valores=t)
        self.assertEqual(cfg.tracker('capybarabr.com'), antes)

    def test_novo_nunca_pede_sozinho(self):
        self.op('tracker', valores=dict(NOVO, pedidos='clique'))
        self.assertIn('novo.example', s.PEDIDOS)
        self.assertNotIn('novo.example', cfg.com_pedidos('sozinho'))
        self.assertFalse(s.pode_publicar_sozinho('novo.example', [], 0))
        self.op('tracker', site='novo.example', valores=dict(NOVO, sistema='auto', pedidos='sozinho'))
        self.assertNotIn('novo.example', s.PEDIDOS)

    def test_pausado_e_desconhecido_nao_sao_lidos(self):
        for x in cfg.sites:
            s.save(x + '.json', dict(status='Conectado'))
        for x in list(cfg.sites):
            self.op('tracker', site=x, valores=dict(cfg.tracker(x), ler=False))
        self.op('tracker', valores=dict(NOVO, sistema='outro'))
        s.save('novo.example.json', dict(status='Conectado'))
        with patch.object(s, 'portal') as portal:
            s.passo(1000)
            portal.assert_not_called()
        self.assertRaises(ValueError, s.portal, 'novo.example', 'collect')

    def test_leitura_do_qbittorrent_chega_a_tela(self):
        aviso = dict(site='samaritano.cc', title='Filme Teste', kind='Parado', state='stoppedUP', volume='', desde=1)
        s.save('torrents.json', dict(at=1234, data=dict(alerts=[aviso], volumes={}, hr=[dict(hash='a', title='Filme Teste', faltam=3600)])))
        e = s.state()
        self.assertEqual((e['qtime'], e['alerts'], len(e['hr'])), (1234, [aviso], 1))

    def test_login_descobre_o_sistema(self):
        class P:
            def wait(self, timeout=None):
                return 0
        for visto, fica in (('caixa', 'caixa'), ('', 'outro')):
            d = self.op('tracker', valores=dict(NOVO, sistema='auto'))['site']
            s.save(d + '.json', dict(status='Conectado', sistema=visto))
            with patch.object(s.subprocess, 'Popen', return_value=P()) as abrir:
                s.portal(d, 'login')
                for _ in range(100):
                    if cfg.tracker(d)['sistema'] != 'auto' and not s.active:
                        break
                    time.sleep(.02)
                time.sleep(.1)
            self.assertEqual(cfg.tracker(d)['sistema'], fica)
            self.assertEqual([c.args[0][3] for c in abrir.call_args_list], ['login', 'collect'][:2 if visto else 1])
            self.op('remover-tracker', site=d)

    def test_pedido_na_fila_sai_quando_o_site_e_desligado(self):
        x = dict(app='radarr', id='radarr-5-0', local=5, title='T', year=2020, season=0, profile=6)
        s.novo_check(x, 'samaritano.cc', pedidos.FILA)
        self.op('tracker', site='samaritano.cc', valores=dict(cfg.tracker('samaritano.cc'), pedidos='nao'))
        with patch.object(s, 'portal') as portal:
            s.despachar()
            portal.assert_not_called()
        self.assertEqual(next(s.checks())['result'], pedidos.RECUSADO)
        self.op('remover-tracker', site='samaritano.cc')
        self.assertEqual((list(s.checks()), len(list(self.dir.glob('check-*')))), ([], 1))


class Regras(Config):
    def test_muda_so_o_editado(self):
        arq = self.hnr(bom=True)
        antes = json.loads(arq.read_text('utf-8-sig'))
        self.op('regra', site='samaritano.cc', valores=dict(propria=True, min_seed_horas=96, ratio_alternativo=1.5, limiar_pct=None, upload_proprio_horas=None, sem_hr=False, inclui_limiar=False))
        d = json.loads(arq.read_text('utf-8-sig'))
        self.assertTrue(arq.read_bytes().startswith(b'\xef\xbb\xbf'))
        self.assertEqual(d['trackers']['samaritano.cc'], dict(nome='Sam', min_seed_horas=96, ratio_alternativo=1.5, extra='fica'))
        self.assertEqual((d['nota'], d['padrao_privado'], d['margem_horas']), ('minha', antes['padrao_privado'], 6))
        self.assertEqual(json.loads(arq.with_name('trackers.json.antes-do-painel').read_text('utf-8-sig')), antes)

    def test_regra_nova_vale_no_calculo(self):
        self.hnr()
        self.op('tracker', valores=NOVO)
        self.assertFalse(cfg.regra_do('novo.example')['propria'])
        self.op('regra', site='novo.example', valores=dict(propria=True, min_seed_horas=10))
        r = cfg.ler_regras()
        self.assertEqual([seeds.regra([h], r)['min_seed_horas'] for h in ('a.novo.example', 'tracker.outro.example', 'x.org')], [10, 10, 168])
        self.op('regra', site='novo.example', valores=dict(propria=False))
        self.assertEqual(list(cfg.ler_regras()['trackers']), ['samaritano.cc'])
        self.op('regra', site='', valores=dict(min_seed_horas=200, margem_horas=3))
        self.assertEqual((cfg.ler_regras()['padrao_privado'], cfg.ler_regras()['margem_horas']), (dict(nome='Outro', min_seed_horas=200), 3))

    def test_recusa_sem_gravar(self):
        arq = self.hnr()
        antes = arq.read_bytes()
        for ruim in (dict(min_seed_horas=None), dict(min_seed_horas=-1), dict(min_seed_horas='5'), dict(min_seed_horas=True), dict(min_seed_horas=5, limiar_pct=101), dict(min_seed_horas=float('nan'))):
            self.assertRaises(ValueError, self.op, 'regra', site='samaritano.cc', valores=dict(ruim, propria=True))
        self.assertEqual(arq.read_bytes(), antes)
        arq.unlink()
        self.assertRaises(ValueError, self.op, 'regra', site='samaritano.cc', valores=dict(propria=True, min_seed_horas=1))


class Conexoes(Config):
    def servidor(self, nome='Radarr', chave='chave-secreta-1'):
        class H(http.server.BaseHTTPRequestHandler):
            def log_message(h, *a):
                pass

            def do_GET(h):
                ok = h.headers.get('X-Api-Key') == chave
                b = json.dumps(dict(appName=nome, version='5')).encode() if ok else b'{}'
                h.send_response(200 if ok else 401)
                h.send_header('Content-Length', str(len(b)))
                h.end_headers()
                h.wfile.write(b)
        sv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
        threading.Thread(target=sv.serve_forever, daemon=True).start()
        self.addCleanup(sv.server_close)
        self.addCleanup(sv.shutdown)
        return f'http://127.0.0.1:{sv.server_port}'

    def test_so_salva_se_funcionar_e_nunca_mostra_a_chave(self):
        u = self.servidor()
        v = dict(url=u, manual=True, chave='chave-errada-1')
        self.assertRaisesRegex(ValueError, 'não foi aceita', self.op, 'conexao', app='radarr', valores=v)
        self.assertFalse((self.dir / 'segredos.json').exists())
        self.assertRaisesRegex(ValueError, 'responde o Radarr', self.op, 'conexao', app='sonarr', valores=dict(v, chave='chave-secreta-1'))
        self.op('testar-conexao', app='radarr', valores=dict(v, chave='chave-secreta-1'))
        self.assertFalse(cfg.conexao('radarr')['manual'])
        self.assertIn('Radarr 5', self.op('conexao', app='radarr', valores=dict(v, chave='chave-secreta-1'))['frase'])
        self.assertEqual((cfg.url('radarr'), cfg.chave('radarr')), (u, 'chave-secreta-1'))
        if os.name == 'posix':
            self.assertEqual(stat.S_IMODE((self.dir / 'segredos.json').stat().st_mode), 0o600)
        tela = json.dumps([painel_config.para_tela(lambda *a, **k: [], s.read), s.state()])
        self.assertNotIn('chave-secreta', tela + (self.dir / 'config.json').read_text())
        self.op('conexao', app='radarr', valores=dict(url=u, manual=True, chave=''))

    def test_chave_guardada_nao_vai_para_outro_endereco(self):
        u = self.servidor()
        self.op('conexao', app='radarr', valores=dict(url=u, manual=True, chave='chave-secreta-1'))
        with patch.object(painel_config.requests, 'get') as pegar:
            for v in (dict(url='http://outro.example', manual=True), dict(url='http://outro.example', manual=False), dict(url='http://a:b@127.0.0.1', manual=False), dict(url='file:///etc/passwd', manual=True, chave='x' * 20)):
                self.assertRaises(ValueError, self.op, 'testar-conexao', app='radarr', valores=v)
            pegar.assert_not_called()

    def test_senha_do_qbittorrent(self):
        with patch.object(painel_config, 'testar_conexao', return_value='ok'):
            v = dict(url='http://127.0.0.1:8080', manual=True, usuario='eu', senha='segredo', conteiner='qbittorrent')
            self.op('conexao', app='qbittorrent', valores=v)
            self.assertEqual(cfg.login_qbittorrent(), dict(username='eu', password='segredo'))
            self.assertRaises(ValueError, self.op, 'conexao', app='qbittorrent', valores=dict(v, conteiner='-v /:/x'))
            self.op('conexao', app='qbittorrent', valores=dict(v, manual=False, senha=''))
        self.assertEqual(cfg.segredos(), {})

    def test_prowlarr(self):
        base = self.dir / 'stack'
        (base / 'config/prowlarr').mkdir(parents=True)
        cfg.mudar('pastas', dict(base=str(base)))
        self.op('tracker', valores=NOVO)
        db = sqlite3.connect(base / 'config/prowlarr/prowlarr.db')
        db.execute('create table Indexers(Name, Settings, Enable)')
        linha = lambda n, d, u, k: db.execute('insert into Indexers values(?,?,1)', (n, json.dumps(dict(definitionFile=d, baseUrl=u, extraFieldData=dict(apikey=k)))))
        linha('Sam', 'samaritano', 'https://samaritano.cc/', 'k1')
        linha('Novo', 'novo-api', 'https://www.novo.example/', 'k2')
        db.commit()
        db.close()
        self.assertEqual([trocas.chave(x) for x in ('samaritano.cc', 'novo.example', 'capybarabr.com')], [('https://samaritano.cc', 'k1'), ('https://www.novo.example', 'k2'), None])
        self.assertRaises(trocas.Recusado, s.cliente_do_site, 'capybarabr.com')
        self.assertIsNone(s.cliente_do_site('dirtybytes.net'))

    def test_sugestoes_do_prowlarr(self):
        base = self.dir / 'stack'
        (base / 'config/prowlarr/Definitions').mkdir(parents=True)
        cfg.mudar('pastas', dict(base=str(base)))
        db = sqlite3.connect(base / 'config/prowlarr/prowlarr.db')
        db.execute('create table Indexers(Name, Settings, Enable)')
        for n, d, u, on in (('Sam', 'samaritano', 'https://samaritano.cc/', 1), ('Livre', 'publico', 'https://publico.example/', 1), ('Outro (API)', 'outro-api', '', 1), ('Nativo', None, 'https://nativo.example/', 1), ('Desligado', None, 'https://off.example', 0)):
            db.execute('insert into Indexers values(?,?,?)', (n, json.dumps(dict(definitionFile=d, baseUrl=u, extraFieldData=dict(apikey='segredo'))), on))
        db.commit()
        db.close()
        yml = lambda n, t: (base / f'config/prowlarr/Definitions/{n}.yml').write_text(t)
        yml('publico', 'type: public\n')
        # Trechos no formato das definições de sites UNIT3D do Prowlarr.
        yml('outro-api', '---\nid: outro-api\ntype: private\nlinks:\n  - https://outro.example/\nsearch:\n  paths:\n    - path: api/torrents/filter\n  fields:\n#    minimumratio:\n#      text: 1.0\n    minimumseedtime:\n      # 7 days (as seconds = 7 x 24 x 60 x 60)\n      text: 604800\n')
        r = painel_config.para_tela(lambda *a, **k: [], s.read)['sugestoes']
        self.assertEqual(r, [dict(nome='Outro', endereco='outro.example', sistema='unit3d', horas=168.0), dict(nome='Nativo', endereco='nativo.example', sistema='auto', horas=None)])
        self.assertNotIn('segredo', json.dumps(r))


class Outros(Config):
    def test_limites_e_avisos(self):
        for v in (dict(leitura_min=5), dict(leitura_min=61), dict(buscas_dia='4'), {}):
            self.assertRaises(ValueError, self.op, 'limites', valores=v)
        self.op('limites', valores=dict(leitura_min=60, aproveitar_pct=80))
        s.agendar('samaritano.cc', 'Conectado')
        self.assertAlmostEqual(s.read('agenda.json', {})['samaritano.cc']['proxima'], time.time() + 3600, delta=5)
        self.assertEqual(trocas.minimo(), .8)
        v = dict(servidor='https://avisos.example', silencio_de=1, silencio_ate=6, resumo_as=10, confirmar_min=5, repetir_h=12)
        self.op('avisos', valores=v)
        self.assertEqual([s.avisos.quieto(h) for h in (0, 1, 5, 6, 23)], [False, True, True, False, False])
        self.assertRaises(ValueError, self.op, 'avisos', valores=dict(v, servidor='https://x/?a=1'))

    @unittest.skipIf(os.name == 'nt', 'a tela só aceita caminhos do Linux, começando com /')
    def test_pastas(self):
        base = self.dir / 'nova'
        v = dict(base=str(base), discos='/tmp', categoria='reaproveitados')
        self.assertRaises(ValueError, self.op, 'pastas', valores=v)
        for a in ('radarr', 'sonarr'):
            (base / 'config' / a).mkdir(parents=True)
            (base / 'config' / a / 'config.xml').write_text('<Config><ApiKey>k</ApiKey></Config>')
        self.assertRaises(ValueError, self.op, 'pastas', valores=v)
        db = sqlite3.connect(base / 'config/radarr/radarr.db')
        db.execute('create table downloadclients(settings)')
        db.execute('insert into downloadclients values(?)', (json.dumps(dict(username='u', password='p')),))
        db.commit()
        db.close()
        for ruim in (dict(discos='/'), dict(discos='/mnt/a'), dict(categoria='../x'), dict(base='rel')):
            self.assertRaises(ValueError, self.op, 'pastas', valores=dict(v, **ruim))
        self.op('pastas', valores=v)
        self.assertEqual((cfg.base(), trocas.pasta('discos'), cfg.chave('sonarr'), cfg.login_qbittorrent()['username']), (base, '/tmp/', 'k', 'u'))

    def test_titulos(self):
        self.op('titulos', valores=dict(perfis_original=[3], pastas={'Doramas': ['K-Dramas/']}, texto_original='A', texto_padrao='B'))
        self.assertEqual([cfg.categoria('sonarr', '/x/k-dramas/y', 1), cfg.categoria('sonarr', '/x', 3), cfg.categoria('sonarr', '/doramas/x', 10)], ['Doramas', 'Doramas', 'Séries'])
        s.novo_check(dict(app='sonarr', id='a', title='T', year=2020, season=1, episodes=[1], profile=3), 'samaritano.cc', pedidos.LIVRE)
        self.assertTrue(next(s.checks())['draft'].endswith('\nA'))
        self.assertRaises(ValueError, self.op, 'titulos', valores=dict(perfis_original=['3']))


del Config
if __name__ == '__main__':
    unittest.main()
