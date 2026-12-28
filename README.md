# Tracker Watch

Painel para quem usa Radarr, Sonarr, Prowlarr e qBittorrent com trackers privados. Ele acompanha H&R, avisos dos sites, torrents removidos e reseed em um lugar só.

> **Versão de teste (0.1.0, alfa).** Nasceu para um computador só, e esta é a primeira que outras pessoas podem instalar. Vai ter erro. [Conte o que aconteceu](https://github.com/guirein1/tracker-watch/issues/new/choose).

*English: early-stage, self-hosted dashboard for private tracker users (H&R, site notices, removed torrents, reseeds) on top of Radarr, Sonarr, Prowlarr and qBittorrent. This is a test release for Docker. The interface is in Portuguese only; issues in English are fine.*

## Antes de usar

- **Leia as regras do seu tracker.** Alguns proíbem automação, e quem responde pela conta é você. Na dúvida, pergunte à equipe do site.
- O app não resolve captcha nem contorna bloqueio. Se o site pedir verificação humana, ele para.
- Use só com conteúdo que você tem direito de baixar e compartilhar.
- **Nada age sozinho no começo.** Pedidos automáticos vêm desligados, e o que mexe em torrents só observa até você ligar em Ajustes. Para testar, deixe assim nos primeiros dias.

## Instalar

Precisa de Linux com Docker e Docker Compose. Em uma pasta nova:

```sh
curl -fLO https://raw.githubusercontent.com/guirein1/tracker-watch/v0.1.0/docker-compose.yml
curl -fL -o .env https://raw.githubusercontent.com/guirein1/tracker-watch/v0.1.0/.env.example
nano .env
docker compose up -d --build
docker compose logs tracker-watch
```

No `.env`, preencha `PUID` e `PGID` iguais aos do seu qBittorrent e `TORRENTS` com a pasta dos torrents. O último comando mostra a **senha do painel**, que só aparece no primeiro início. A primeira montagem baixa os programas do Debian e leva alguns minutos.

Depois, abra http://127.0.0.1:8796 e siga esta ordem em **Ajustes**:

1. **Conexões:** ponha o endereço e a chave de API do Radarr e do Sonarr, e o usuário e a senha do qBittorrent.
2. **Trackers:** adicione o seu site. Se não souber o sistema, deixe em "Descobrir depois do login".
3. **Regra de H&R:** confira as horas do seu site. Sem regra própria, vale a geral, de 168 horas.
4. **Entrar:** abre uma aba com a janela do site. Faça o login ali e clique em **Confirmar sessão**.

### Que endereço usar nas conexões

| Onde estão os programas | Endereço |
|---|---|
| Neste computador, com a porta aberta | `http://host.docker.internal:7878` |
| Na mesma rede do Docker | `http://radarr:7878` |
| Em outro computador | `http://IP-dele:7878` |

Para usar os nomes, copie o serviço `tracker-watch` para o `docker-compose.yml` dos seus outros programas.

### Pastas

O app precisa ver os arquivos **no mesmo caminho que o qBittorrent**. Se no qBittorrent eles ficam em `/downloads`, ponha `TORRENTS_NO_QBITTORRENT=/downloads`.

As pastas de configuração do qBittorrent e do Prowlarr são opcionais e entram só para leitura:

- **qBittorrent:** sem ela, o app não confere nem retoma torrents.
- **Prowlarr:** sem ela, o app não sugere seus trackers nem procura versões novas. Com ela, o app consegue ler as chaves de API guardadas lá.

## O que funciona

A cada mudança, um teste automático instala o pacote em uma máquina limpa, ao lado do Radarr, do Sonarr, do Prowlarr e do qBittorrent, com um site de mentira:

- senha do painel, conexões e cadastro de tracker;
- login no site pela janela dentro do navegador;
- leitura das mensagens do site e reconhecimento do sistema UNIT3D;
- conferência de um arquivo peça por peça e volta a semear;
- reinício do contêiner sem perder login nem configuração.

O app também mostra quanto tempo de seed falta, troca torrent removido pela versão nova com hardlink, prepara pedidos sem repetir os que já existem e manda avisos ao celular pelo ntfy. Isso já é usado fora do Docker, mas **ainda não foi provado neste pacote**.

## O que ainda não sabemos ou falta

- **Sites com Cloudflare.** A verificação pode recusar a janela dentro do Docker. Se recusar, o app não tem como contornar. É o que mais precisamos que você teste.
- **Outros sistemas.** O app lê UNIT3D, Amigos Share e sites com `/mailbox` e `/hnr`. Nos outros, acompanha só pelo qBittorrent.
- Retomar torrents quando um disco volta e reiniciar o qBittorrent não funcionam no Docker.
- Só foi testado em processador x86-64.
- A tela está só em português, e parte do código é compacta demais.

## Segurança e privacidade

- O painel só atende neste computador. Para abrir na rede, use `ESCUTAR=0.0.0.0` no `.env`. **Nunca exponha na internet**: use uma VPN.
- A pasta `dados/` guarda os logins dos sites, as chaves e a senha do qBittorrent. Não compartilhe nem ponha em cópia pública.
- Nada é enviado para nós. O app só fala com os seus programas, com os sites que você cadastrou e, se você ligar, com o ntfy.
- O contêiner não recebe acesso ao Docker e roda sem root. O isolamento extra do navegador costuma ser negado pelo Docker; nesse caso vale só o do contêiner, e o registro avisa. Por isso, cadastre só sites em que você confia.

Esqueceu a senha? Apague `dados/acesso.json` e rode `docker compose restart`. A nova aparece no registro.

## Contar um problema

Em **Ajustes > Relatório**, o app monta um texto com versões e estados, sem nome de site, título, endereço, usuário ou chave. Leia, copie e cole em uma [issue](https://github.com/guirein1/tracker-watch/issues/new/choose). A issue é pública e aparece com o seu usuário do GitHub: se quiser ficar anônimo, use uma conta separada.

**Nunca cole** passkey, cookie, chave de API, link de download, nome de usuário, o registro completo ou a tela com seus torrents.

## Atualizar, voltar e remover

- **Atualizar:** copie a pasta `dados/`, troque a versão nas duas linhas do `docker-compose.yml` e rode `docker compose up -d --build`.
- **Voltar:** ponha a versão antiga e a cópia de `dados/` no lugar.
- **Remover:** `docker compose down` e apague a pasta. Seus torrents e programas não são tocados.

## Rodar sem Docker

Precisa de Linux com ambiente gráfico e Python 3.11 ou mais novo:

```sh
sudo apt install python3-requests python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1
python3 server.py
```

| Variável | Para que serve | Padrão |
|---|---|---|
| `TRACKERWATCH_DADOS` | Pasta de tudo que o app grava | `dados` nesta pasta |
| `TRACKERWATCH_SENHA` | Escolher a senha do painel, com pelo menos 8 letras | criada no primeiro início |
| `TRACKERWATCH_PORTA` | Porta do painel | `8796` |
| `TRACKERWATCH_ESCUTAR` | Quem alcança o painel | `127.0.0.1` |
| `TRACKERWATCH_URL` | Link nos avisos do celular | vazio |
| `TRACKERWATCH_BASE` | Pasta que tem `config/` dos programas | `/srv/media-stack` |

Testes: `python3 test.py`, `python3 test_config.py` e `python3 test_acesso.py`. Nenhum acessa um site de verdade.

## Como ajudar

Testar com o seu tracker já ajuda muito. Python, Docker, interface e conhecimento de trackers também.

## Licença

[GPL-3.0-or-later](LICENSE). Sem garantia de nenhum tipo.
