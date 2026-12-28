import cenario_de_teste
import re,server as s, tempfile, data,unittest,leitura,seeds,pedidos,avisos,json,time,io,trocas,os,posixpath,shutil,hashlib,urllib.error
from urllib.parse import parse_qs
from unittest.mock import patch
from pathlib import Path
import config
config.PASTA=Path(tempfile.mkdtemp());config.carregar()  # os testes nunca leem nem gravam a configuração de verdade
class Approval(unittest.TestCase):
 def test_guard(self):
  with tempfile.TemporaryDirectory() as tmp,patch.object(data,'HOME',Path(tmp)),patch.object(s,'HOME',Path(tmp)),patch.object(s,'portal') as portal,patch.object(s,'current') as live:
   domain='samaritano.cc'
   x=dict(app='radarr',id='radarr-5-0',title='Teste',year=2026,season=0)
   s.save(domain+'.json',{'status':'Conectado'})
   s.save('pending.json',dict(data=[x]))
   args=dict(action='review',id=x['id'],site=domain)
   self.assertRaises(ValueError,s.operate,args)
   live.return_value=x;s.operate(args)
   d=next(s.checks());key='check-'+d['token']+'.json'
   args.update(action='approve',token=d['token'],confirm=True,onde='computador')
   self.assertRaises(ValueError,s.operate,args)
   d['result']='Possível duplicata';s.save(key,d);self.assertRaises(ValueError,s.operate,args)
   d['result']='Sem correspondência';s.save(key,d);live.return_value=None;self.assertRaises(ValueError,s.operate,args)
   live.return_value=x;s.operate(args);self.assertRaises(ValueError,s.operate,args)
   self.assertEqual(portal.call_count,2)
class Leituras(unittest.TestCase):
 def test_tenta_de_novo_e_so_depois_chama(self):
  a={};esperas=[]
  for _ in range(4):
   a=leitura.proxima(a,'O site não respondeu',1000);esperas.append((a['proxima']-1000,a['ajuda']))
  self.assertEqual(esperas,[(120,''),(600,''),(1800,''),(21600,'falha')])
  self.assertEqual(leitura.proxima(a,'Conectado',1000),dict(falhas=0,proxima=2800,ajuda='',erro=''))
 def test_login_chama_na_hora(self):
  a=leitura.proxima({},'Sessão expirada',1000)
  self.assertEqual((a['proxima'],a['ajuda']),(None,'login'))
 def test_registro_nao_repete(self):
  f=leitura.proxima({},'x',0)
  self.assertIn('2 min',leitura.narrar('A',{},f,0))
  self.assertIn('voltou',leitura.narrar('A',f,leitura.proxima(f,'Conectado',0),0))
  self.assertIsNone(leitura.narrar('A',{'falhas':0},leitura.proxima({},'Conectado',0),0))
  self.assertIsNone(leitura.narrar('A',{'falhas':4,'ajuda':'falha'},leitura.proxima({'falhas':4},'x',0),0))
 def test_mensagens(self):
  m=lambda t,sec='Mensagens':dict(kind='Mensagens',title=t,secao=sec)
  um=leitura.juntar([],[m('Aviso há 5 minutos')],[],100)
  self.assertEqual(um[0]['visto'],0)
  dois=leitura.juntar(um,[m('Aviso há 2 horas'),m('Outro S02')],[],200)
  self.assertEqual([x['visto'] for x in dois],[0,200])
  self.assertEqual(len(leitura.juntar([m('Velha','H&R')],[m('Nova')],['H&R'],300)),2)
class Painel(unittest.TestCase):
 def setUp(self):
  tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.dir=Path(tmp.name)
  for p in (patch.object(config,'PASTA',self.dir),patch.object(config,'_dados',None),patch.object(config,'problema',''),patch.object(data,'HOME',self.dir),patch.object(s,'HOME',self.dir),patch.object(s,'active',{}),patch.object(s,'acervo',dict(falhas=0,proxima=10**12)),patch.object(s,'registro',leitura.Registro(self.dir/'eventos.db'))):
   p.start();self.addCleanup(p.stop)
class Ciclo(Painel):
 def test_site_que_falhou_volta_a_ser_lido(self):
  site='samaritano.cc';s.save(site+'.json',{'status':'Sessão expirada ou acesso bloqueado'})
  with patch.object(s,'portal') as portal:
   s.passo(1000);portal.assert_called_once_with(site,'collect')
   s.agendar(site,'O site não respondeu');portal.reset_mock()
   agora=int(time.time());s.passo(agora+60);portal.assert_not_called()
   s.passo(agora+130);portal.assert_called_once_with(site,'collect')
   s.agendar(site,'Sessão expirada');portal.reset_mock()
   s.passo(agora+10**6);portal.assert_not_called()
  self.assertEqual(len(s.registro.recentes()),2)
 def test_uma_leitura_por_vez(self):
  for x in s.sites:s.save(x+'.json',{'status':'Conectado'})
  with patch.object(s,'portal') as portal:
   s.active['samaritano.cc']='collect';s.passo(1000);portal.assert_not_called()
   s.active['samaritano.cc']='login';s.passo(1000);portal.assert_called_once()
   self.assertNotEqual(portal.call_args[0][0],'samaritano.cc')
 def test_painel_sobrevive_a_arquivo_ruim(self):
  (self.dir/'torrents.json').write_text('{quebrado');(self.dir/'samaritano.cc.json').write_text('')
  with patch.object(s.cfg,'base',lambda:self.dir):e=s.state()
  json.dumps(e)
  self.assertEqual(len(e['sites']),5);self.assertEqual(e['falhas'],[])
  self.assertTrue((self.dir/'torrents.json.corrompido').exists())
 def test_leitura_sem_resultado_conta_como_falha(self):
  site='samaritano.cc';s.save(site+'.json',{'status':'Conectado','checked':1})
  class P:
   def wait(self,timeout=None):return 0
  with patch.object(s.subprocess,'Popen',return_value=P()):s.portal(site,'collect')
  for _ in range(100):
   if not s.active:break
   time.sleep(.02)
  self.assertEqual(s.read('agenda.json',{})[site]['falhas'],1)
CFG={'margem_horas':0,'padrao_privado':{'nome':'?','min_seed_horas':100},'trackers':{'a.b':{'nome':'A','min_seed_horas':10,'limiar_pct':10,'ratio_alternativo':1}}}
class FakeQ:
 """qBittorrent de mentira: guarda estados e o que foi pedido."""
 def __init__(self,ts,depois):self.ts=ts;self.depois=depois;self.pedidos=[]
 def __call__(self,path,corpo=None):
  if path=='torrents/info':return io.BytesIO(json.dumps(self.ts).encode())
  if path.startswith('torrents/files'):
   t=next(t for t in self.ts if path.endswith('='+t['hash']));return io.BytesIO(json.dumps(t['files']).encode())
  hs=corpo.decode().split('=')[1].split('%7C');self.pedidos.append((path.split('/')[1],hs))
  for t in self.ts:
   if t['hash'] in hs:t['state']=self.depois.get(t['hash'],'stalledUP') if 'start' in path else 'stoppedDL'
  return io.BytesIO(b'')
class TrocaNoPainel(Painel):
 def test_uma_falha_nao_para_as_outras(self):
  P=lambda h,i:dict(hash=h,title='T'+h,site='samaritano.cc',kind='Exclusão confirmada',acao='juntar',novo=dict(id=i,nome='N'+i),reuso=1,motivo='',visto=1)
  data.save('trocas.json',{'a':P('a','1'),'b':P('b','1'),'c':P('c','2')});feitas=[]
  def ex(q,planos,h,*a,**k):
   feitas.append(h)
   return ({x:dict(planos[x],falhou=5,falha='motivo claro') for x in 'ab'},'') if h=='a' else ({h:dict(planos[h],feito=5)},'Troquei')
  s.troca.acquire()
  with patch.object(s,'qlist',lambda:None),patch.object(s,'bibliotecas',lambda:[]),patch.object(s.trocas,'limpar_trocados',lambda *a:{}),patch.object(s.trocas,'executar',ex),patch.object(s,'anotar') as an:s.trocar('juntar')
  self.assertEqual(feitas,['a','c']);self.assertFalse(s.troca.locked());f=s.vida['troca_fim'];self.assertEqual((f['certos'],f['ruins'],f['erro']),(1,2,''))
  self.assertIn('motivo claro',an.call_args_list[0][0][0]);r={p['hash']:p for p in s.resumo_trocas({})};self.assertEqual(r['b']['falha'],'motivo claro');self.assertTrue(r['c']['feito'])
 def test_erro_geral_aparece_a_cada_clique(self):
  data.save('trocas.json',{});
  def cai():raise OSError(111,'x')
  for _ in range(2):
   s.troca.acquire()
   with patch.object(s,'qlist',cai),patch.object(s,'anotar') as an:s.trocar('juntar')
   self.assertEqual(an.call_count,1);self.assertTrue(s.vida['troca_fim']['erro']);self.assertFalse(s.troca.locked())
 def test_conferencias_repetidas_saem(self):
  c=lambda t,i,r,criado,**k:data.save('check-'+t+'.json',dict(token=t,item=dict(id=i),site='samaritano.cc',at=time.time(),criado=time.time()-criado,result=r,**k))
  c('1','x','Inconclusivo',9);c('2','x','Sem correspondência',5);c('3','x','Sem correspondência',7);c('4','y','Publicado',9,approved=1);c('5','z','Inconclusivo',1,leitor=s.LEITOR);c('6','w','Não publicado',1,leitor=2)
  s.arrumar_conferencias();self.assertEqual({c['token'] for c in s.checks()},{'2','4','5'})
class ReseedNoPainel(Painel):
 def test_um_erro_nao_para_os_outros(self):
  data.save('torrents.json',dict(data=dict(reseeds=[dict(hash=h,title='T'+h,site='samaritano.cc',arquivos=True) for h in 'ab'])))
  def f(q,h,bt):
   if h=='a':raise urllib.error.HTTPError('x',403,'',{},io.BytesIO(b'Forbidden'))
   return True,'Semeando'
  class T:
   def __init__(t,target,**k):t.f=target
   def start(t):t.f()
  with patch.object(s,'qlist',lambda:None),patch.object(s.seeds,'conferir_e_semear',f),patch.object(s.threading,'Thread',T),patch.object(s,'anotar') as an:s.conferir_reseeds('todos')
  self.assertEqual(list(data.read('reseeds.json',{})),['b']);self.assertIn('erro 403',an.call_args_list[0][0][0]);self.assertFalse(s.mao.locked())
class SessaoQbit(unittest.TestCase):
 """Servidor HTTP de verdade com o que o registro mostrou: 403 Forbidden quando a sessão vence no meio do trabalho."""
 def test_entra_de_novo_no_403(self):
  import client,http.server,threading
  conta=dict(login=0,usos=0,posts=[])
  class H(http.server.BaseHTTPRequestHandler):
   def log_message(h,*a):pass
   def r(h,c,b,**k):
    h.send_response(c)
    for n,v in k.items():h.send_header(n.replace('_','-'),v)
    h.send_header('Content-Length',str(len(b)));h.end_headers();h.wfile.write(b)
   def do_POST(h):
    corpo=h.rfile.read(int(h.headers['Content-Length']))
    if h.path.endswith('auth/login'):conta['login']+=1;conta['usos']=0;return h.r(200,b'Ok.',Set_Cookie=f"SID={conta['login']}; path=/")
    h.do(corpo)
   def do_GET(h):h.do(b'')
   def do(h,corpo):
    conta['usos']+=1
    if conta.get('sempre') or conta['usos']>2 or h.headers.get('Cookie')!=f"SID={conta['login']}":return h.r(403,b'Forbidden')
    conta['posts'].append(corpo);h.r(200,b'[]')
  sv=http.server.ThreadingHTTPServer(('127.0.0.1',0),H);threading.Thread(target=sv.serve_forever,daemon=True).start();self.addCleanup(sv.server_close);self.addCleanup(sv.shutdown)
  q=client.qlist('http://127.0.0.1:%d'%sv.server_port,dict(username='u',password='p'))
  for i in range(7):self.assertEqual(q('torrents/x',b'c%d'%i).read(),b'[]')
  self.assertEqual(conta['posts'],[b'c%d'%i for i in range(7)]);self.assertEqual(conta['login'],4)
  conta['sempre']=True
  with self.assertRaises(urllib.error.HTTPError):q('torrents/x')
class Seeds(unittest.TestCase):
 def falta(self,**t):return seeds.faltam(dict(total_size=1000,**t),seeds.regra(['x.a.b'],CFG),CFG)
 def test_regra_de_hr(self):
  self.assertEqual(self.falta(downloaded=1000,seeding_time=3600),9*3600)
  self.assertEqual(self.falta(downloaded=1000,seeding_time=36000),0)
  self.assertEqual(self.falta(downloaded=100,seeding_time=0),0)
  self.assertEqual(self.falta(downloaded=1000,uploaded=1000),0)
  self.assertEqual(self.falta(downloaded=0,seeding_time=5),0)
  self.assertEqual(seeds.regra(['zzza.b'],CFG)['nome'],'?')
 def test_parados(self):
  t=lambda h,e,n='x':dict(hash=h,state=e,name=n)
  ts=[t('1','stoppedUP'),t('2','stoppedUP'),t('3','stoppedDL'),t('4','stoppedUP','Uma.Serie.Bem.Longa.S01.1080p'),t('5','stoppedUP')]
  self.assertEqual(seeds.retomaveis(ts,{'1','3','5'},['Reseed: Uma Serie Bem Longa S01 1080p!'],{'5'}),['1','4'])
 def test_para_o_que_comecar_a_baixar(self):
  q=FakeQ([dict(hash='a',state='missingFiles'),dict(hash='b',state='missingFiles')],{'b':'downloading'})
  self.assertEqual(seeds.retomar(q,['a','b'],espera=1,passo=0),(1,1))
  self.assertEqual(q.pedidos[-1],('stop',['b']))
 def test_disco_so_retoma_completos(self):
  with tempfile.TemporaryDirectory() as d:
   d=Path(d);(d/'ok').write_bytes(b'12345');(d/'curto').write_bytes(b'1')
   f=lambda n:[dict(name=n,size=5,priority=1)]
   t=lambda h,n:dict(hash=h,state='missingFiles',content_path=(d/n).as_posix(),save_path=d.as_posix(),files=f(n))
   q=FakeQ([t('a','ok'),t('b','curto'),t('c','ok'),t('d','nao')],{})
   def grava(h,p):(d/(h+'.fastresume')).write_bytes(b'd6:pieces%d:%se'%(len(p),p));(d/(h+'.torrent')).write_bytes(b'd4:infod6:pieces200:'+b'x'*200+b'ee')
   for h in 'abd':grava(h,b'\xff\xc0')
   grava('c',b'\xff\x80')
   with patch.object(seeds.time,'sleep'):self.assertEqual(seeds.retomar_disco(q,d.as_posix(),d),(1,3))
   self.assertEqual(q.pedidos,[('start',['a'])])
 def test_disco_trocado(self):
  with tempfile.TemporaryDirectory() as d,patch.object(seeds.os.path,'ismount',return_value=True):
   fs=Path(d,'fstab');fs.write_text('UUID=abc '+d+' ntfs3 rw 0 0\n');self.assertFalse(seeds.disco_certo(d,fs))
   Path(d,'.qb-volume-id').write_text('outro\n');self.assertFalse(seeds.disco_certo(d,fs))
   Path(d,'.qb-volume-id').write_text('abc\n');self.assertTrue(seeds.disco_certo(d,fs))
class Automacao(Painel):
 def setUp(self):
  super().setUp()
  for p in (patch.object(s,'observado',{}),patch.object(s,'tentativas',{}),patch.object(s,'vida',dict(ciclo=0,erro='',discos={},mao=''))):p.start();self.addCleanup(p.stop)
  s.save('torrents.json',{'data':{'volumes':{'/mnt/x':30},'parados':['h1']}})
 def cuidar(self,estado,agora=10**6):
  with patch.object(s,'situacao_dos_discos',return_value={'/mnt/x':dict(estado=estado,n=30)}),patch.object(s,'executar') as e:
   s.cuidar(agora);return [c.args[0] for c in e.call_args_list]
 def test_observa_por_padrao(self):
  self.assertEqual(self.cuidar('voltou')+self.cuidar('voltou')+self.cuidar('preso'),[])
  self.assertEqual(len(s.registro.recentes()),3)
 def test_ligada_age_com_limite(self):
  s.operate(dict(action='automacao',nome='disco',modo='ligada'))
  self.assertEqual(self.cuidar('fora'),[]);self.assertEqual(self.cuidar('preso'),[])
  feitas=sum((self.cuidar('voltou',10**6+i*900) for i in range(20)),[])
  self.assertEqual(feitas,['/mnt/x']*3)
 def test_reinicio_depende_do_disco(self):
  s.operate(dict(action='automacao',nome='reinicio',modo='ligada'));self.assertEqual(self.cuidar('preso'),[])
  s.operate(dict(action='automacao',nome='disco',modo='ligada'));self.assertEqual(self.cuidar('preso'),['/mnt/x'])
 def test_ajuste_invalido(self):
  self.assertRaises(ValueError,s.operate,dict(action='automacao',nome='disco',modo='x'))
  self.assertRaises(ValueError,s.operate,dict(action='retomar',alvo='/etc'))
class Pedidos(unittest.TestCase):
 X=dict(id='a',title='Um Filme',original='A Movie',year=2000)
 def d(self,q,rows=(),empty=False):return dict(queries=[q],rows=list(rows),empty=empty)
 def test_termos(self):
  self.assertEqual(pedidos.termos(self.X),['Um Filme','A Movie'])
  self.assertEqual(pedidos.termos(dict(title='O Poço Escuro',original='貞子3D')),['O Poço Escuro'])
 def test_so_afirma_vazio_com_prova(self):
  j=lambda *a,**k:pedidos.julgar(self.X,'Um Filme',self.d(*a,**k))[0]
  self.assertEqual(j('um filme',empty=True),pedidos.LIVRE)
  self.assertEqual(j('um filme'),pedidos.INCERTO)
  self.assertEqual(j('outro',empty=True),pedidos.INCERTO)
  self.assertEqual(j('um filme',['Outro'],empty=True),pedidos.INCERTO)
  self.assertEqual(j('um filme',['UM  FILME 2000 1080p'],empty=True),pedidos.DUPLICATA)
  self.assertEqual(pedidos.julgar(self.X,'Um Filme',None)[0],pedidos.INCERTO)
  f=lambda rows,antes,estavel=True,empty=False:pedidos.julgar(self.X,'Um Filme',dict(self.d('um filme',rows,empty),antes=antes,estavel=estavel))[0]
  self.assertEqual(f([],25),pedidos.LIVRE);self.assertEqual(f([],25,estavel=False),pedidos.INCERTO)
  self.assertEqual(f([],0,empty=True),pedidos.INCERTO)  # a lista nem tinha carregado
  self.assertEqual(f(['Outro']*25,25),pedidos.INCERTO);self.assertEqual(f(['Um Outro Filme'],25),pedidos.DUPLICATA)
 def test_texto_dos_sites(self):
  for t in ('There is no result in database for query','Não há resultado no banco de dados para consulta','Nenhum pedido encontrado'):self.assertRegex(t.lower(),pedidos.VAZIO)
 def test_ano_no_titulo(self):
  x=dict(title='Uma Série (2023)',original='Uma Série (2023)',year=2023)
  self.assertEqual(pedidos.termos(x),['Uma Série']);self.assertEqual(pedidos.com_ano(x),'Uma Série (2023)');self.assertEqual(pedidos.sem_ano('1923'),'1923')
 def test_nao_encontrado_exige_prova(self):
  i=[dict(name='Samaritano (Prowlarr)',enableInteractiveSearch=True)];n=lambda r=(),i=i,h=():pedidos.no_acervo('samaritano.cc',list(r),i,list(h))[0]
  self.assertIsNone(n());self.assertEqual(n(i=[]),pedidos.INCERTO)
  self.assertEqual(n(h=[dict(source='IndexerStatusCheck',message='Indexers unavailable due to failures: Samaritano (Prowlarr)')]),pedidos.INCERTO)
  self.assertIsNone(n(h=[dict(source='IndexerStatusCheck',message='Indexers unavailable due to failures: Outro')]))
  self.assertEqual(n([dict(title='x',indexer='Samaritano (Prowlarr)',rejected=True,rejections=['idioma'])]),pedidos.EXISTE)
  self.assertIsNone(n([dict(title='x',indexer='Outro',rejected=True)]));self.assertEqual(n([dict(title='x',indexer='Outro',rejected=False)]),pedidos.EXISTE)
 def test_sonarr_sem_busca_no_site(self):
  # Texto e limite de uso como no registro do Sonarr: o Amigos Share fora por alguns minutos.
  i=[dict(name='Amigos Share Club (Prowlarr)',enableInteractiveSearch=True),dict(name='CapybaraBR (API)',enableInteractiveSearch=True)]
  h=[dict(source='IndexerStatusCheck',message='Indexers unavailable due to failures: Amigos Share Club (Prowlarr), CapybaraBR (API)')]
  self.assertEqual(pedidos.no_acervo('amigos-share.club',[],i,h),(None,pedidos.SEM_BUSCA))
  self.assertEqual(pedidos.no_acervo('capybarabr.com',[],i,h)[0],pedidos.INCERTO)
  self.assertEqual(pedidos.no_acervo('amigos-share.club',[dict(title='x')],i,h)[0],pedidos.EXISTE)
 def test_so_o_que_passou_no_ensaio(self):
  self.assertFalse(pedidos.aceita(dict(tipos=['radarr']),dict(app='sonarr')));self.assertTrue(pedidos.aceita(dict(tipos=['radarr','sonarr']),dict(app='sonarr')))
 def test_ritmo(self):
  c=lambda i,t,r=pedidos.DUPLICATA,**k:dict(item={'id':i},site='s',criado=t,result=r,auto=True,**k)
  p=[dict(id=str(i),year=i) for i in range(20)];e=lambda cs,t:(pedidos.escolher(p,cs,'s',t) or {}).get('id')
  self.assertEqual(e([],0),'19');self.assertEqual(e([c('19',0)],60),None);self.assertEqual(e([c('19',0)],5400),'18')
  self.assertIsNone(e([c(str(i),i*5400) for i in range(4)],5*5400))
  self.assertIsNotNone(e([c(str(i),i*5400) for i in range(4)],86400))
  self.assertIsNone(e([c(str(i),i,pedidos.INCERTO) for i in range(3)],9**9))
  self.assertIsNone(e([dict(c(str(i),0,pedidos.LIVRE),site='z') for i in range(10)],9**9))
class FluxoDoPedido(Painel):
 def setUp(self):
  super().setUp();self.site='samaritano.cc';self.x=dict(app='radarr',id='radarr-5-0',local=5,title='Teste',year=2026,season=0,profile=6)
  s.save(self.site+'.json',{'status':'Conectado'});s.save('pending.json',dict(data=[self.x]))
  for p in (patch.object(s,'current',return_value=self.x),patch.object(s,'portal'),patch.object(s,'lupa',s.threading.Lock()),patch.object(s,'api',side_effect=self.arr)):p.start();self.addCleanup(p.stop)
  self.achados=[];self.idx=[dict(name='Samaritano (API) (Prowlarr)',enableInteractiveSearch=True)]
 def arr(self,a,path,espera=65):return self.achados if path.startswith('release') else self.idx if path=='indexer' else []
 def espera(self,cond):
  for _ in range(200):
   if cond():return
   time.sleep(.01)
  self.fail('não terminou')
 def op(self,a,**k):s.operate(dict(action=a,site=self.site,**k))
 def c(self):return next(s.checks())
 def muda(self,**k):d=self.c();d.update(k);s.save('check-'+d['token']+'.json',d)
 def test_do_clique_ao_envio(self):
  self.op('buscar',id=self.x['id']);t=self.c()['token'];self.espera(lambda:s.portal.called);s.portal.assert_called_once_with(self.site,'buscar',t)
  self.assertRaises(ValueError,self.op,'approve',token=t,confirm=True)
  self.muda(result=pedidos.LIVRE,at=int(time.time())-1000);self.assertRaises(ValueError,self.op,'approve',token=t,confirm=True)
  self.op('reconferir',token=t);self.assertEqual(self.c()['result'],pedidos.BUSCANDO)
  self.muda(result=pedidos.LIVRE,at=int(time.time()));self.op('approve',token=t,confirm=True)
  self.assertEqual(s.portal.call_count,2)
  self.assertRaises(ValueError,self.op,'descartar',token=t);self.assertRaises(ValueError,self.op,'buscar',id=self.x['id'])
  self.op('cancelar',token=t);self.op('approve',token=t,confirm=True);self.op('enviado',token=t);self.assertTrue(self.c()['sent'])
  self.assertRaises(ValueError,self.op,'cancelar',token=t)
 def test_cada_site_anda_sozinho(self):
  """O caso de Uma Série: um site publicou, outro está parado, e o terceiro tem de funcionar."""
  outros=['capybarabr.com','amigos-share.club'];self.idx=[dict(name=n,enableInteractiveSearch=True) for n in ('Samaritano (Prowlarr)','CapybaraBR (Prowlarr)','Amigos Share (Prowlarr)')]
  for o in outros:s.save(o+'.json',{'status':'Conectado'})
  self.op('buscar',id=self.x['id']);self.espera(lambda:s.portal.call_count==1)
  self.muda(result=pedidos.PUBLICADO,approved=1,sent=True)
  with patch.dict(s.active,{outros[0]:'buscar'}):
   s.operate(dict(action='buscar',site=outros[0],id=self.x['id']))
   s.operate(dict(action='buscar',site=outros[1],id=self.x['id']))
   self.espera(lambda:s.portal.call_count==2);self.assertEqual(s.portal.call_args[0][:2],(outros[1],'buscar'))
  self.assertEqual({c['site']:c['result'] for c in s.checks()},{self.site:pedidos.PUBLICADO,outros[0]:pedidos.FILA,outros[1]:pedidos.BUSCANDO})
  self.assertRaises(ValueError,self.op,'buscar',id=self.x['id'])
  s.arrumar_conferencias();self.assertEqual(len(list(s.checks())),3)
 def test_uma_busca_serve_para_todos_os_sites(self):
  s.save('capybarabr.com.json',{'status':'Conectado'});self.achados=[dict(title='Teste.2026',indexer='Outro',rejected=False)]
  s.lupa.acquire()
  self.op('buscar',id=self.x['id']);s.operate(dict(action='buscar',site='capybarabr.com',id=self.x['id']))
  s.procurar_no_acervo(self.c()['token']);self.assertEqual([c['result'] for c in s.checks()],[pedidos.EXISTE]*2)
 def test_de_fabrica_nada_roda_sozinho(self):
  self.assertNotIn('ligada',s.modos().values());s.procurar_sozinho(10**9);self.assertEqual(list(s.checks()),[]);s.portal.assert_not_called()
 def test_nunca_envia_nem_aprova_sozinho(self):
  s.operate(dict(action='automacao',nome='busca',modo='ligada'))
  s.procurar_sozinho(10**9);self.assertEqual(self.c()['auto'],True);self.assertFalse(self.c().get('approved'))
  s.procurar_sozinho(10**9);self.assertEqual(len(list(s.checks())),1)
 def test_nao_pede_o_que_ja_existe(self):
  self.achados=[dict(title='Teste.2026',indexer='Outro',rejected=False)]
  self.op('buscar',id=self.x['id']);self.espera(lambda:self.c()['result']==pedidos.EXISTE);s.portal.assert_not_called()
 def test_busca_do_arr_falhou(self):
  with patch.object(s,'api',side_effect=s.requests.ConnectionError):
   self.op('buscar',id=self.x['id']);self.espera(lambda:self.c()['result']==pedidos.INCERTO)
  s.portal.assert_not_called()
 def test_desligada(self):
  s.operate(dict(action='automacao',nome='busca',modo='desligada'));s.procurar_sozinho(10**9);self.assertEqual(list(s.checks()),[])
 def test_busca_interrompida(self):
  self.op('buscar',id=self.x['id']);self.espera(lambda:s.portal.called);s.recuperar_buscas();self.assertEqual(self.c()['result'],pedidos.INCERTO)
class Avisos(Painel):
 def test_confirma_espera_a_manha_e_nao_repete(self):
  p={'a':'A'};f,m=avisos.decidir(p,{},0,12);self.assertEqual(f,[])
  self.assertEqual(avisos.decidir(p,m,400,23)[0],[])
  f,m=avisos.decidir(p,m,400,12);self.assertEqual(f,['A'])
  self.assertEqual(avisos.decidir(p,m,10**6,12)[0],[])
  _,m=avisos.decidir({},m,500,12);_,m=avisos.decidir(p,m,600,12);self.assertEqual(avisos.decidir(p,m,1000,12)[0],[])
  self.assertEqual(avisos.decidir(p,m,60000,12)[0],['A'])
 def test_texto_sem_dados_pessoais(self):
  e=dict(sites={'samaritano.cc':dict(name='Samaritano',agenda=dict(ajuda='login'))},discos={'/mnt/x':dict(estado='fora',n=1)},hr=[dict(title='Filme',semeando=False)],checks=[])
  t=' '.join(avisos.pendencias(e).values())+avisos.resumo(e)
  for nome in ('amaritano','/mnt','Filme'):self.assertNotIn(nome,t)
 def test_desligado_nao_envia(self):
  with patch.object(avisos,'enviar') as env:
   s.avisar(1);env.assert_not_called()
   s.operate(dict(action='avisos',avisos=True));t=s.read('ajustes.json',{})['topico'];self.assertGreater(len(t),20)
   s.operate(dict(action='automacao',nome='busca',modo='ligada'));self.assertEqual(s.read('ajustes.json',{})['topico'],t)
   s.operate(dict(action='testar-aviso'));env.assert_called_once()
class Publicar(unittest.TestCase):
 x=dict(app='sonarr',title='Série',year=2020,season=2,episodes=[3],category='Doramas',tmdb=5,tvdb=6,imdb='tt0012345')
 def test_campos(self):
  c=pedidos.campos(self.x,'t');self.assertEqual((c['nome'],c['episodio'],c['imdb']),('Série (2020) S02E03',3,'12345'))
  c=pedidos.campos(dict(self.x,episodes=[1,2]),'t');self.assertEqual((c['nome'],c['episodio']),('Série (2020) S02',0))
 def test_programa_de_tv_nao_vira_software(self):
  for nomes in (['Filmes','Series','Animes','Cursos','Jogos','Programas','Dublagens - Series'],['Filmes','Series','Animes','Games','Programas','Séries - Qualidade Alternativa']):
   def cat(c,g=()):return next(n for r in pedidos.campos(dict(self.x,category=c,genres=g),'')['categorias'] for n in nomes if re.search(r,n,re.I))
   for c in ('Programas de TV','Doramas','Desenhos','Séries'):self.assertEqual(cat(c),'Series')
   self.assertEqual(cat('Desenhos',['Anime']),'Animes');self.assertEqual(cat('Filmes'),'Filmes')
 def test_limite(self):
  self.assertEqual(pedidos.ler_limite('Regras. Máximo de 10 pedidos abertos por usuário.')[0],10)
  self.assertEqual(pedidos.ler_limite('Limite de 3 pedidos por dia')[0],None)
  self.assertEqual(pedidos.ler_limite('Há 40 pedidos'),(None,''))
 def test_cabe(self):
  i=dict(at=1,publica=True,custo=100,saldo=500,abertos=4,tipos=["radarr"])
  self.assertIn('Falta testar',pedidos.cabe({k:v for k,v in i.items() if k!='tipos'},None))
  self.assertEqual(pedidos.cabe(i,None),'');self.assertEqual(pedidos.cabe(i,5),'')
  for ruim,l in ((i,4),(dict(i,saldo=50),None),(dict(i,custo=None),None),(dict(i,publica=False),None),({},None)):self.assertTrue(pedidos.cabe(ruim,l))
 def test_travas(self):
  c=lambda r,t,**k:dict(site='s',result=r,tentou=t,**k)
  self.assertTrue(pedidos.publicacao_travada([c(pedidos.DUVIDA,2)],'s'))
  self.assertFalse(pedidos.publicacao_travada([c(pedidos.DUVIDA,2,sent=True)],'s'))
  self.assertFalse(pedidos.publicacao_travada([c(pedidos.RECUSADO,2),c(pedidos.PUBLICADO,1)],'s'))
  self.assertTrue(pedidos.publicacao_travada([c(pedidos.RECUSADO,2),c(pedidos.RECUSADO,1)],'s'))
  self.assertEqual(pedidos.feitos_hoje([dict(site='s',auto=True,clicou=1000),dict(site='s',auto=False,clicou=1000)],'s',2000),1)
class Reseed(unittest.TestCase):
 def montar(self,estraga=False,recheck=1):
  d=tempfile.mkdtemp();self.addCleanup(shutil.rmtree,d);b=lambda v:Trocas.torrent(None,*v)
  arqs={'a.mkv':os.urandom(3000),'b.srt':os.urandom(70),'c.mkv':os.urandom(500)};Path(d,'h.torrent').write_bytes(b(('N',arqs)))
  for n,c in arqs.items():
   Path(d,'N').mkdir(exist_ok=True);Path(d,'N',n).write_bytes(c[:-1]+bytes([c[-1]^1]) if estraga and n=='c.mkv' else c)
  t=dict(hash='h',name='N',state='stoppedDL',save_path=d,progress=0,amount_left=9);self.cmd=[]
  def q(path,data=None):
   if path=='torrents/info':v=[t]
   elif 'files' in path:v=[dict(name='N/'+n,size=len(c),priority=1,progress=0) for n,c in arqs.items()]
   else:
    self.cmd.append(path.split('/')[1]);v=''
    if 'recheck' in path:t.update(progress=recheck,amount_left=0 if recheck==1 else 9,state='stoppedUP' if recheck==1 else 'stoppedDL')
    if 'start' in path:t['state']='stalledUP'
   return io.BytesIO(json.dumps(v).encode())
  with patch.object(seeds.time,'sleep'):return seeds.conferir_e_semear(q,'h',Path(d),limite=1,passo=.001)
 def test_completo_semeia(self):self.assertTrue(self.montar()[0]);self.assertEqual(self.cmd,['recheck','start'])
 def test_um_byte_errado_nao_toca_no_qbittorrent(self):
  ok,frase=self.montar(estraga=True);self.assertFalse(ok);self.assertIn('%',frase);self.assertEqual(self.cmd,[])
 def test_qbittorrent_discorda(self):self.assertFalse(self.montar(recheck=.9)[0]);self.assertNotIn('start',self.cmd)
 def test_sem_historico(self):
  self.assertTrue(seeds.sem_historico(dict(downloaded=0,uploaded=0,seeding_time=0)));self.assertFalse(seeds.sem_historico(dict(downloaded=5)))
  self.assertTrue(seeds.confirmado('Filme.Teste.2.2003.DTS.mkv',['Filme Teste 2 2003 DTS 1080p H&R']));self.assertFalse(seeds.confirmado('Filme.Teste.2.2003.DTS.mkv',['Outro filme']))
class Trocas(unittest.TestCase):
 """Arquivos de verdade e um qBittorrent de mentira."""
 @classmethod
 def setUpClass(cls):
  if not os.path.isdir('/tmp'):os.mkdir('/tmp');cls.addClassCleanup(os.rmdir,'/tmp')  # no Windows é a raiz da unidade atual
 def setUp(self):
  self.recusa=0;self.d='/tmp/'+os.path.basename(tempfile.mkdtemp(dir='/tmp'));self.ap=[];self.ts={};self.fs={};self.msg={}
  for p in (patch.object(trocas,'GRANDE',1000),patch.dict(config.dados()['pastas'],discos='/tmp/')):p.start();self.addCleanup(p.stop)
  # O app trata os caminhos do qBittorrent como caminhos do Linux. No Linux, join e normpath já são estes.
  for n,f in (('ismount',lambda x:True),('join',posixpath.join),('normpath',posixpath.normpath)):p=patch.object(trocas.os.path,n,f);p.start();self.addCleanup(p.stop)
  self.addCleanup(shutil.rmtree,self.d)
 def por(self,h,nome,arqs,completo=True,msg='Torrent has been deleted'):
  pasta=self.d+'/Downloads/'+h
  for n,b in arqs.items():
   f=Path(pasta,nome,n);f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(b)
  self.ts[h]=dict(hash=h,name=nome,save_path=pasta,content_path=pasta+'/'+nome,downloaded=20,progress=1 if completo else .4,amount_left=0 if completo else 9,state='stalledUP' if completo else 'stalledDL')
  self.fs[h]=[dict(name=nome+'/'+n,size=len(b) if completo else len(b)*2,progress=1 if completo else .4) for n,b in arqs.items()]
  self.msg[h]=msg;return dict(hash=h,title=nome,site='samaritano.cc',kind='Exclusão confirmada')
 def torrent(self,nome,arqs,tam=64):
  def b(v):return b'i%de'%v if isinstance(v,int) else b'%d:'%len(v)+v if isinstance(v,bytes) else b'l'+b''.join(map(b,v))+b'e' if isinstance(v,list) else b'd'+b''.join(b(k)+b(v[k]) for k in sorted(v))+b'e'
  tudo=b''.join(arqs.values());ps=b''.join(hashlib.sha1(tudo[i:i+tam]).digest() for i in range(0,len(tudo),tam))
  return b({b'announce':b'x',b'info':{b'name':nome.encode(),b'piece length':tam,b'pieces':ps,b'files':[{b'length':len(v),b'path':[k.encode()]} for k,v in arqs.items()]}})
 def q(self,path,data=None,tipo=None):
  if path=='torrents/add' and self.recusa:raise urllib.error.HTTPError('http://x/segredo',self.recusa,'',{},io.BytesIO(b'Conflict'))
  out=lambda v:io.BytesIO(json.dumps(v).encode())
  if path=='torrents/info':return out(list(self.ts.values()))
  h=path.split('hash=')[-1]
  if path.startswith('torrents/files'):return out(self.fs[h])
  if path.startswith('torrents/trackers'):return out([dict(url='https://t/a',msg=self.msg[h])])
  self.ap.append((path,data))
  if path=='torrents/add':
   c=data.split(b'x-bittorrent\r\n\r\n')[1].rsplit(b'\r\n--',1)[0];nova=trocas.abrir(c)[1]
   self.ts[nova]=dict(hash=nova,name='novo',progress=self.prog,amount_left=1,state='stoppedDL',save_path='',content_path='')
  if path=='torrents/delete':
   for h in parse_qs(data.decode())['hashes'][0].split('|'):self.ts.pop(h,None)
  return out('Ok')
 def site(self,cands,conteudo=b''):
  class S:
   buscar=lambda s,t:cands
   baixar=lambda s,l:conteudo
  return lambda x:S()
 def plano(self,rs,site,raizes=()):return trocas.planejar(self.q,rs,{},raizes,site,10**9,pausa=0)
 def test_nome(self):
  i=trocas.ident
  self.assertTrue(trocas.mesma_obra(i('Uma.Serie.2020.S01E03.1080p.WEB-DL'),i('Uma Serie S01 1080p WEB-DL')))
  self.assertFalse(trocas.mesma_obra(i('Uma.Serie.S01E03.1080p'),i('Uma Serie S02 1080p')))
  self.assertFalse(trocas.mesma_obra(i('Uma.Serie.S01E03.1080p'),i('Uma Serie S01 720p')))
  self.assertFalse(trocas.mesma_obra(i('Uma.Serie.S01.1080p'),i('Uma Serie S01E03 1080p')))
 def test_episodios_viram_pacote(self):
  a,b,c=(os.urandom(5000) for _ in range(3))
  r=[self.por('a'*40,'Uma.Serie.S01E01.1080p',{'Uma.Serie.S01E01.mkv':a}),self.por('b'*40,'Uma.Serie.S01E02.1080p',{'Uma.Serie.S01E02.mkv':b})]
  arqs={'Uma.Serie.S01E01.mkv':a,'Uma.Serie.S01E02.mkv':b,'Uma.Serie.S01E03.mkv':c};t=self.torrent('Uma.Serie.S01.1080p',arqs)
  s=self.site([dict(id='9',nome='Uma Serie S01 1080p',hash='f',arquivos=[(k,len(v)) for k,v in arqs.items()],link='l')],t)
  p=self.plano(r,s);self.assertEqual({v['acao'] for v in p.values()},{'juntar'});self.prog=.65
  with patch.object(trocas.time,'sleep'):m,frase=trocas.executar(self.q,p,'a'*40,(),s,1)
  self.assertEqual(len(m),2);self.assertIn('Troquei 2',frase)
  novo=self.d+'/Downloads/reaproveitados/Uma.Serie.S01.1080p/Uma.Serie.S01E01.mkv'
  self.assertTrue(os.path.samefile(novo,self.d+'/Downloads/'+'a'*40+'/Uma.Serie.S01E01.1080p/Uma.Serie.S01E01.mkv'))
  p.update(m);self.assertEqual(trocas.limpar_trocados(self.q,p),{});self.ts[p['a'*40]['nova']]['progress']=1
  self.assertEqual(len(trocas.limpar_trocados(self.q,p)),2);self.assertNotIn('a'*40,self.ts);self.assertIn(b'deleteFiles=false',self.ap[-1][1])
 def test_conteudo_diferente_nao_entra(self):
  a=os.urandom(5000);r=self.por('a'*40,'Filme.2020.1080p',{'f.mkv':a});ruim={'f.mkv':os.urandom(5000)}
  s=self.site([dict(id='9',nome='Filme 2020 1080p',hash='f',arquivos=[('f.mkv',5000)],link='l')],self.torrent('Filme.2020.1080p',ruim))
  p=self.plano([r],s);m,_=trocas.executar(self.q,p,'a'*40,(),s,1)
  self.assertEqual(m['a'*40]['acao'],'conferir');self.assertEqual(self.ap,[]);self.assertFalse(Path(self.d,'Downloads/reaproveitados').exists())
 def test_desfaz_se_a_conferencia_falha(self):
  a=os.urandom(5000);r=self.por('a'*40,'Filme.2020.1080p',{'f.mkv':a});t=self.torrent('Filme.2020.1080p',{'f.mkv':a});self.prog=0
  s=self.site([dict(id='9',nome='Filme 2020 1080p',hash='f',arquivos=[('f.mkv',5000)],link='l')],t);p=self.plano([r],s)
  with patch.object(trocas.time,'sleep'):m,_=trocas.executar(self.q,p,'a'*40,(),s,1)
  self.assertEqual(m['a'*40]['acao'],'conferir');self.assertEqual(list(self.ts),['a'*40])
  self.assertFalse(Path(self.d,'Downloads/reaproveitados/Filme.2020.1080p/f.mkv').exists());self.assertEqual(Path(self.d,'Downloads','a'*40,'Filme.2020.1080p/f.mkv').read_bytes(),a)
 def pronto(self):
  a=os.urandom(5000);r=self.por('a'*40,'Filme.2020.1080p',{'f.mkv':a});self.prog=1;self.conteudo=self.torrent('Filme.2020.1080p',{'f.mkv':a})
  s=self.site([dict(id='9',nome='Filme 2020 1080p',hash='f',arquivos=[('f.mkv',5000)],link='l')],self.conteudo);return s,self.plano([r],s)
 def test_recusa_do_qbittorrent_tenta_o_outro_caminho(self):
  s,p=self.pronto();self.recusa=409
  def cmd(c,h,pasta):self.recusa=0;trocas.adicionar(self.q,c,pasta);return 0,''
  with patch.object(trocas.time,'sleep'),patch.object(trocas,'adicionar_por_comando',cmd):m,frase=trocas.executar(self.q,p,'a'*40,(),s,1,renovar=lambda:self.q)
  self.assertIn('Troquei 1',frase);self.assertTrue(m['a'*40]['feito'])
 def test_falha_mantem_o_plano_e_diz_o_motivo(self):
  s,p=self.pronto();self.recusa=409;agora=iter(range(0,10**6,20))
  with patch.object(trocas.time,'sleep'),patch.object(trocas.time,'time',lambda:next(agora)),patch.object(trocas,'adicionar_por_comando',lambda *a:(1,'nao deu')):m,frase=trocas.executar(self.q,p,'a'*40,(),s,1)
  x=m['a'*40];self.assertEqual((frase,x['acao']),('','juntar'));self.assertIn('erro 409 (Conflict)',x['falha']);self.assertIn('nao deu',x['falha']);self.assertNotIn('segredo',x['falha'])
  self.assertFalse(Path(self.d,'Downloads/reaproveitados/Filme.2020.1080p').exists());self.assertEqual(list(self.ts),['a'*40])
  p.update(m);self.recusa=0
  with patch.object(trocas.time,'sleep'):m,frase=trocas.executar(self.q,p,'a'*40,(),s,1)
  self.assertTrue(m['a'*40]['feito']);self.assertNotIn('falha',m['a'*40])
 def test_link_nunca_aparece_no_motivo(self):
  import requests
  r=requests.Response();r.status_code=403;e=requests.HTTPError('403 for url https://x/download?rsskey=segredo',response=r)
  self.assertEqual(trocas.explicar(e),'erro 403');self.assertNotIn('segredo',trocas.explicar(requests.ConnectionError('https://x/segredo')))
 def test_completo_sem_versao_sai_e_mantem(self):
  r=self.por('a'*40,'Filme.2020.1080p',{'f.mkv':b'x'*5000});s=self.site([]);p=self.plano([r],s);self.assertEqual(p['a'*40]['acao'],'soltar')
  trocas.executar(self.q,p,'a'*40,(),s,1);self.assertEqual(len(self.ap),1);self.assertIn(b'deleteFiles=false',self.ap[0][1]);self.assertNotIn('a'*40,self.ts)
 def test_incompleto_apaga(self):
  r=self.por('a'*40,'Filme.2020.1080p',{'f.mkv':b'x'*50},completo=False);s=self.site([]);p=self.plano([r],s);self.assertEqual(p['a'*40]['acao'],'apagar')
  trocas.executar(self.q,p,'a'*40,(),s,1);self.assertIn(b'deleteFiles=true',self.ap[0][1])
 def test_nao_apaga_o_que_ja_existia(self):
  r=self.por('a'*40,'Filme.2020.1080p',{'f.mkv':b'x'*50},completo=False);self.ts['a'*40]['downloaded']=0
  p=self.plano([r],self.site([]))['a'*40];self.assertEqual(p['acao'],'conferir');self.assertIn('já existiam',p['motivo'])
 def test_incompleto_com_trava(self):
  r=self.por('a'*40,'Filme.2020.1080p',{'f.mkv':b'x'*50},completo=False);s=self.site([])
  self.assertEqual(self.plano([r],s,[self.d+'/Downloads'])['a'*40]['acao'],'conferir')
  p=self.plano([r],s);os.link(self.ts['a'*40]['content_path']+'/f.mkv',self.d+'/outro');m,_=trocas.executar(self.q,p,'a'*40,(),s,1)
  self.assertEqual(m['a'*40]['acao'],'conferir');os.unlink(self.d+'/outro')
  self.ts['b']=dict(self.ts['a'*40],hash='b');self.assertEqual(self.plano([r],s)['a'*40]['acao'],'conferir');self.assertEqual(self.ap,[])
 def test_voltou_a_ser_reconhecido(self):
  r=self.por('a'*40,'Filme.2020.1080p',{'f.mkv':b'x'*50},completo=False);s=self.site([]);p=self.plano([r],s);self.msg['a'*40]=''
  m,_=trocas.executar(self.q,p,'a'*40,(),s,1);self.assertEqual(m['a'*40]['acao'],'conferir');self.assertEqual(self.ap,[])
 def test_site_fora_nao_decide(self):
  def cai(x):raise OSError
  self.assertEqual(self.plano([self.por('a'*40,'Filme.2020.1080p',{'f.mkv':b'x'*50},completo=False)],cai),{})
 def test_sem_api(self):
  self.assertEqual(self.plano([self.por('a'*40,'Filme.2020.1080p',{'f.mkv':b'x'*5000})],lambda s:None)['a'*40]['acao'],'soltar')
from test_config import Migracao,Trackers,Regras,Conexoes,Outros
if __name__=='__main__':unittest.main()
