import urllib.error,urllib.request as u,urllib.parse as enc,json,http.cookiejar
import config as cfg
def rad(path,body=None):
 return json.load(u.urlopen(u.Request(cfg.url('radarr')+'/api/v3/'+path,headers={'X-Api-Key':cfg.chave('radarr'),'Content-Type':'application/json'},data=json.dumps(body).encode() if body else None),timeout=45))
def qlist(base=None,s=None):
 """Sessão no qBittorrent. Sem argumentos, usa a conexão guardada; com eles, testa outra."""
 base=base or cfg.url('qbittorrent');s=s or cfg.login_qbittorrent()
 sessao={}
 def entrar():
  sessao['op']=u.build_opener(u.HTTPCookieProcessor(http.cookiejar.CookieJar()))
  sessao['op'].open(u.Request(base+'/api/v2/auth/login',headers={'Referer':base+'/'},data=enc.urlencode({k:s[k] for k in ('username','password')}).encode()),timeout=30).read()
 def q(path,data=None,tipo=None):
  # A sessão do qBittorrent vence em menos de um minuto; o 403 é o aviso de que é preciso entrar de novo.
  for vez in range(3):
   try:return sessao['op'].open(u.Request(base+'/api/v2/'+path,headers={'Referer':base+'/',**({'Content-Type':tipo} if tipo else {})},data=data),timeout=30)
   except urllib.error.HTTPError as e:
    if e.code!=403 or vez==2:raise
    e.close();entrar()
 entrar()
 return q
