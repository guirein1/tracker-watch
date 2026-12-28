import urllib.error,urllib.request as u,urllib.parse as enc,json,sqlite3,xml.etree.ElementTree as et,http.cookiejar,os,config
QBIT='http://127.0.0.1:8080'
def rad(path,body=None):
 key=et.parse(config.BASE/'config/radarr/config.xml').findtext('ApiKey')
 return json.load(u.urlopen(u.Request('http://127.0.0.1:7878/api/v3/'+path,headers={'X-Api-Key':key,'Content-Type':'application/json'},data=json.dumps(body).encode() if body else None),timeout=45))
def qlist():
 db=sqlite3.connect(f'file:{config.BASE}/config/radarr/radarr.db?mode=ro',uri=True)
 s=json.loads(db.execute('select settings from downloadclients').fetchone()[0])
 sessao={}
 def entrar():
  sessao['op']=u.build_opener(u.HTTPCookieProcessor(http.cookiejar.CookieJar()))
  sessao['op'].open(u.Request(QBIT+'/api/v2/auth/login',headers={'Referer':QBIT+'/'},data=enc.urlencode({k:s[k] for k in ('username','password')}).encode()),timeout=30).read()
 def q(path,data=None,tipo=None):
  # A sessão do qBittorrent vence em menos de um minuto; o 403 é o aviso de que é preciso entrar de novo.
  for vez in range(3):
   try:return sessao['op'].open(u.Request(QBIT+'/api/v2/'+path,headers={'Referer':QBIT+'/',**({'Content-Type':tipo} if tipo else {})},data=data),timeout=30)
   except urllib.error.HTTPError as e:
    if e.code!=403 or vez==2:raise
    e.close();entrar()
 entrar()
 return q
