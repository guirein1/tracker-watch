# Tracker Watch

Painel para quem usa Radarr, Sonarr, Prowlarr e qBittorrent com trackers privados. Ele acompanha H&R, avisos dos sites, torrents removidos e reseed em um lugar só.

> **Versão inicial (alfa).** Foi feita para um computador só e ainda não se instala facilmente em outro. O código está aberto para quem quiser ajudar a chegar lá.

*English: early-stage, self-hosted dashboard for private tracker users (H&R, site notices, removed torrents, reseeds) on top of Radarr, Sonarr, Prowlarr and qBittorrent. It currently runs on one kind of setup only. Contributors welcome; issues in English are fine.*

## O que já faz

- Mostra quanto tempo de seed falta em cada torrent, pelas regras de cada tracker.
- Lê mensagens, notificações e avisos de H&R dos sites, com o login que você mesmo faz.
- Confere os arquivos peça por peça e volta a semear só o que está 100%.
- Troca um torrent removido pela versão nova, reaproveitando os arquivos com hardlink.
- Retoma os torrents quando um disco volta.
- Procura se um título já foi pedido antes de preparar ou publicar um pedido, com limite por dia.
- Manda avisos ao celular pelo ntfy, sem citar site nem título. Vem desligado.

**Nada age sozinho no começo.** Pedidos automáticos e buscas de pedidos vêm desligados, e o que mexe em torrents só observa até você ligar em Ajustes.

## Antes de usar

- **Leia as regras do seu tracker.** Alguns proíbem automação, e quem responde pela conta é você. Na dúvida, pergunte à equipe do site.
- O app não resolve captcha nem contorna bloqueio. Se o site pedir verificação humana, ele para.
- Use só com conteúdo que você tem direito de baixar e compartilhar.

## Limitações

- Linux com ambiente gráfico: o login nos sites abre uma janela GTK/WebKit.
- Só reconhece os sites escritos em `data.py` e `portal.py`. Ainda não há módulos.
- Espera uma pasta com `config/radarr`, `config/sonarr`, `config/prowlarr` e `config/qbittorrent`, as portas padrão em `127.0.0.1` e o qBittorrent em um contêiner chamado `qbittorrent`, da imagem da LinuxServer.
- Lê as chaves e a senha do qBittorrent direto dos arquivos do Radarr, do Sonarr e do Prowlarr.
- **O painel não tem login.** Ele só atende em `127.0.0.1:8796`. Para usar na rede, coloque um proxy com senha na frente. Nunca exponha na internet.
- Algumas ações chamam o Docker para falar com o qBittorrent ou reiniciá-lo.
- A tela está só em português, e parte do código é compacta demais. Reorganizar é uma das primeiras tarefas.

## Como rodar

Precisa de Python 3.11 ou mais novo, PyGObject, GTK 3 e WebKitGTK 4.1. No Debian e no Ubuntu:

```sh
sudo apt install python3-requests python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1
cp trackers.example.json trackers.json   # ajuste com as regras dos seus sites
TRACKERWATCH_BASE=/caminho/da/sua/pasta python3 server.py
```

Abra http://127.0.0.1:8796/, vá em Ajustes e clique em Entrar no site que você usa. O `tracker-watch.service` serve de exemplo para deixar rodando.

| Variável | Para que serve | Padrão |
|---|---|---|
| `TRACKERWATCH_BASE` | Pasta com as configurações dos programas | `/srv/media-stack` |
| `TRACKERWATCH_REGRAS` | Regras de H&R | `trackers.json` nesta pasta |
| `TRACKERWATCH_NOME` | Endereço usado atrás do proxy | `trackerwatch.lan` |
| `TRACKERWATCH_PERFIS_ORIGINAL` | Perfis do Sonarr em que você prefere áudio original, como `10,11` | vazio |

Os números de `trackers.example.json` são inventados. Confira os do seu site.

Testes, sem acessar nenhum site: `python3 test.py`

## Próximos passos

1. Login nos sites sem janela, para funcionar em Docker.
2. Configuração pela tela e uso das APIs, no lugar de ler os arquivos dos outros programas.
3. Um módulo por tracker, que a comunidade possa manter.
4. Login no painel.
5. Botão de reportar bug que não expõe a pessoa, sem telemetria em segundo plano.
6. Tradução para o inglês.

## Como ajudar

Abra uma issue contando o que quer fazer ou testar. Python, Docker, interface e conhecimento de trackers ajudam muito.

**Nunca cole em uma issue** passkey, cookie, chave de API, link de download, nome de usuário ou a tela com seus torrents. Os arquivos `.json` e a pasta `profiles/` que o app cria são pessoais.

## Licença

[GPL-3.0-or-later](LICENSE). Sem garantia de nenhum tipo.
