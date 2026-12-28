"""Regras das leituras automáticas: novas tentativas, mensagens novas e registro do que foi feito.
Nada aqui abre janela nem acessa a rede, por isso tudo pode ser testado."""
import re, sqlite3, time

INTERVALO = 1800                  # leitura normal, a cada 30 minutos
TENTATIVAS = (120, 600, 1800)     # espera antes de cada nova tentativa
DEPOIS = 6 * 3600                 # já pediu ajuda, mas segue tentando de tempos em tempos
LIDO = ('Conectado', 'Consulta parcial')
PRECISA_LOGIN = 'Sessão expirada'


def proxima(agenda, status, agora, intervalo=INTERVALO):
    """Recebe a agenda de um site e o resultado da leitura. Devolve a agenda nova."""
    if status in LIDO:
        return dict(falhas=0, proxima=agora + intervalo, ajuda='', erro='')
    falhas = agenda.get('falhas', 0) + 1
    if status == PRECISA_LOGIN:
        # Insistir não resolve: só o dono da conta pode entrar.
        return dict(falhas=falhas, proxima=None, ajuda='login', erro=status)
    if falhas <= len(TENTATIVAS):
        return dict(falhas=falhas, proxima=agora + TENTATIVAS[falhas - 1], ajuda='', erro=status)
    return dict(falhas=falhas, proxima=agora + DEPOIS, ajuda='falha', erro=status)


def espera(segundos):
    if segundos < 3600:
        return f'{segundos // 60} min'
    return f'{segundos // 3600} h'


def narrar(nome, antes, depois, agora):
    """Frase para o registro, ou None quando não há nada digno de nota."""
    if not depois['falhas']:
        n = antes.get('falhas', 0)
        return f'{nome} voltou a ser lido depois de {n} ' + ('falha' if n == 1 else 'falhas') if n else None
    if depois['ajuda'] == 'login':
        return None if antes.get('ajuda') == 'login' else f'{nome} pediu login. Leitura pausada até você entrar'
    if depois['ajuda'] == 'falha':
        return None if antes.get('ajuda') == 'falha' else f'{nome} falhou {depois["falhas"]} vezes seguidas. Próxima tentativa em {espera(DEPOIS)}'
    return f'Leitura do {nome} falhou. Nova tentativa em {espera(depois["proxima"] - agora)}'


_TEMPO = re.compile(r'\b(há |about )?(\d+|um|uma|an?|few|poucos) ?(segundo|minuto|hora|dia|semana|m[eê]s|ano|second|minute|hour|day|week|month|year|min|sec|s|m|h|d)(e?s)?\b( atrás| ago)?', re.I)


def chave(m):
    """Identifica a mensagem sem o "há 5 minutos", que muda a cada leitura."""
    return m['kind'] + '|' + ' '.join(_TEMPO.sub('', m['title']).split())


def juntar(antigas, novas, falhas, agora):
    """Mantém a data em que cada mensagem apareceu e preserva as seções que não puderam ser lidas."""
    vistas = {chave(m): m.get('visto', 0) for m in antigas}
    saida = [dict(m, visto=vistas.get(chave(m), agora if antigas else 0)) for m in novas]
    return saida + [m for m in antigas if m.get('secao') in falhas]


class Registro:
    """Histórico das ações automáticas, em SQLite."""

    def __init__(self, arquivo):
        self.arquivo = str(arquivo)
        with self._abrir() as db:
            db.execute('create table if not exists eventos(id integer primary key, quando integer, texto text, site text)')
        db.close()

    def _abrir(self):
        return sqlite3.connect(self.arquivo, timeout=10)

    def anotar(self, texto, site='', quando=None):
        db = self._abrir()
        with db:
            db.execute('insert into eventos(quando,texto,site) values(?,?,?)', (int(quando or time.time()), texto, site))
            db.execute('delete from eventos where id <= (select max(id) from eventos) - 2000')
        db.close()

    def recentes(self, n=40):
        db = self._abrir()
        try:
            return [dict(quando=q, texto=t, site=s) for q, t, s in db.execute('select quando,texto,site from eventos order by id desc limit ?', (n,))]
        finally:
            db.close()
