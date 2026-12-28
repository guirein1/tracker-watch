"""Site de mentira, com a forma de um UNIT3D: login por formulário e páginas de tabela. Usuário e senha: teste / Senha-çã#1."""
import http.server, ssl, urllib.parse

MENU = '<nav><a href="/users/teste/conversations">Mensagens</a> <a href="/users/teste/notifications">Notificações</a></nav>'
LINHAS = {'conversations': 'Bem-vindo ao site de teste', 'notifications': 'Aviso de teste para todos'}


class Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def pagina(self, corpo, status=200, extra=()):
        b = ('<!doctype html><meta charset=utf-8><title>Site de teste</title><body style="font:20px sans-serif">' + corpo).encode()
        self.send_response(status)
        for k, v in [('Content-Type', 'text/html'), ('Content-Length', str(len(b))), *extra]: self.send_header(k, v)
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path.startswith('/announce'):
            b = b'd8:intervali1800e5:peers0:e'
            self.send_response(200); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
            return
        if 'sessao=certa' not in (self.headers.get('Cookie') or ''):
            return self.pagina('<h1>Site de teste</h1><form method=post action=/login><p><input name=u autofocus placeholder=Usuário style="font-size:24px"><p><input name=p type=password placeholder=Senha style="font-size:24px"><p><button style="font-size:24px">Entrar</button></form>')
        nome = urllib.parse.urlsplit(self.path).path.rsplit('/', 1)[-1]
        linha = LINHAS.get(nome)
        self.pagina(MENU + '<main><h1>Você entrou</h1>' + ('<table><thead><tr><th>Título</th></tr></thead><tbody>' + (f'<tr><td>{linha}</td></tr>' if linha else '') + '</tbody></table>' if nome else '') + '</main>')

    def do_POST(self):
        d = urllib.parse.parse_qs(self.rfile.read(int(self.headers['Content-Length'])).decode())
        ok = d.get('u') == ['teste'] and d.get('p') == ['Senha-çã#1']
        print('login', 'certo' if ok else 'errado', d.get('u'), d.get('p'), flush=True)
        self.pagina('', 303, [('Location', '/')] + ([('Set-Cookie', 'sessao=certa; Max-Age=864000; Path=/; Secure; HttpOnly')] if ok else []))


s = http.server.ThreadingHTTPServer(('', 443), Site)
c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
c.load_cert_chain('/cert/site.crt', '/cert/site.key')
s.socket = c.wrap_socket(s.socket, server_side=True)
s.serve_forever()
