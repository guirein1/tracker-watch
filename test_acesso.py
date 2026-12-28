import cenario_de_teste
import http.client, json, os, threading, unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch
import acesso, config as cfg, diagnostico, server as s


class Acesso(unittest.TestCase):
    def setUp(self):
        (cfg.PASTA / 'acesso.json').unlink(missing_ok=True)
        acesso.erros.clear()
        self.senha = acesso.preparar()
        self.srv = ThreadingHTTPServer(('127.0.0.1', 0), s.Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.origem = f'http://127.0.0.1:{self.srv.server_port}'
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def pede(self, metodo, caminho, corpo=None, **cab):
        c = http.client.HTTPConnection('127.0.0.1', self.srv.server_port, timeout=10)
        cab = {k.replace('_', '-'): v for k, v in cab.items()}
        c.request(metodo, caminho, json.dumps(corpo) if corpo is not None else None, {'Content-Type': 'application/json', **cab})
        r = c.getresponse()
        texto = r.read().decode(errors='replace')
        c.close()
        return r, texto

    def entra(self, senha):
        return self.pede('POST', '/entrar', dict(senha=senha), Origin=self.origem)

    def test_senha_nasce_uma_vez_e_so_fica_o_hash(self):
        self.assertGreaterEqual(len(self.senha), 16)
        self.assertIsNone(acesso.preparar())
        self.assertNotIn(self.senha, (cfg.PASTA / 'acesso.json').read_text())
        if os.name == 'posix':    # o Windows não tem estas permissões
            self.assertEqual((cfg.PASTA / 'acesso.json').stat().st_mode & 0o77, 0)

    def test_senha_escolhida(self):
        with patch.dict(os.environ, TRACKERWATCH_SENHA='curta'), self.assertRaises(SystemExit):
            acesso.preparar()
        with patch.dict(os.environ, TRACKERWATCH_SENHA='uma-senha-boa'):
            self.assertIsNone(acesso.preparar())
        self.assertTrue(acesso.entrar('uma-senha-boa'))
        with self.assertRaises(ValueError):
            acesso.entrar(self.senha)

    def test_sem_senha_nada_abre(self):
        for caminho in ('/state', '/config', '/diagnostico', '/tela/ws', '/novnc/core/rfb.js', '/conexoes.json', '/acesso.json'):
            with self.subTest(caminho):
                r, texto = self.pede('GET', caminho)
                self.assertIn(r.status, (401, 404))
                self.assertNotIn('hash', texto)
        self.assertEqual(self.pede('GET', '/saude')[0].status, 200)
        r, texto = self.pede('GET', '/')
        self.assertIn('entrar.js', texto)
        self.assertEqual(self.pede('POST', '/action', dict(action='sync'), Origin=self.origem)[0].status, 403)

    def test_entrar_e_usar(self):
        r, _ = self.entra(self.senha)
        self.assertEqual(r.status, 200)
        cookie = r.headers['Set-Cookie']
        self.assertIn('HttpOnly', cookie)
        self.assertIn('SameSite=Strict', cookie)
        r, texto = self.pede('GET', '/', Cookie=cookie.split(';')[0])
        self.assertIn('ui.js', texto)
        self.assertEqual(self.pede('GET', '/', Cookie='trackerwatch=inventado')[1].count('ui.js'), 0)

    def test_erros_seguidos_esperam(self):
        for _ in range(5):
            self.assertNotEqual(self.entra('errada')[0].status, 200)
        r, texto = self.entra(self.senha)
        self.assertNotEqual(r.status, 200)
        self.assertIn('Muitas tentativas', texto)

    def test_outro_site_nao_entra(self):
        self.assertNotEqual(self.pede('POST', '/entrar', dict(senha=self.senha), Origin='https://outro.example')[0].status, 200)

    def test_visualizador_nao_abre_outros_arquivos(self):
        for c in ('/novnc/../acesso.json', '/novnc/core/../../x.js', '/novnc/vnc.html', '/novnc/core/%2e%2e/x.js'):
            self.assertIsNone(acesso.novnc(c))


class Relatorio(unittest.TestCase):
    def test_nada_pessoal(self):
        segredo = 'SEGREDO'
        def api(*a, **k): return dict(version='6.0.4 ' + segredo)
        falso = dict(torrents=dict(error=segredo + ' /home/x', data=dict(alerts=[segredo])), pending=dict(error='http://' + segredo))
        def read(nome, padrao=None):
            if nome == 'agenda.json': return {c['dominio']: dict(falhas=segredo) for c in cfg.dados()['trackers']}
            return falso.get(nome[:-5], dict(status=segredo, failed=[segredo, 'Mensagens'], title=segredo))
        with patch.object(s, 'api', api), patch.object(s, 'read', read), patch.object(s, 'qlist', side_effect=OSError(segredo)), \
             patch.object(cfg, 'indexadores_prowlarr', side_effect=OSError(segredo)), patch.dict(s.vida, erro=segredo + ' 10.0.0.1'):
            t = diagnostico.montar(s)
        self.assertNotIn(segredo, t)
        for c in cfg.dados()['trackers']:
            self.assertNotIn(c['dominio'], t)
            self.assertNotIn(c['nome'], t)
        self.assertIn('Tracker 5', t)
        self.assertIn('sem ler: Mensagens', t)


if __name__ == '__main__':
    unittest.main()
