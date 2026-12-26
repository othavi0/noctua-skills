# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).
Sem versionamento por tag ainda, este arquivo acompanha o `main`.

## [Unreleased]

- `browse-up`: comando `reclaim` no `dev-up.cjs`. Com menos de 4 GiB de memória
  disponível, ele para os servidores que ninguém usa há 2 h, do mais parado para o
  mais recente, até caber, e imprime `RECLAIMED` com a porta e a pasta de cada um.
  O `serve` e o `up` fazem o mesmo antes de subir outro. `DEV_UP_ROOM_GB` e
  `DEV_UP_IDLE_MIN` mudam os limites, e `DEV_UP_IDLE_MIN=0` desliga.

- `nuvem`: build e E2E passam a rodar numa sessão do Claude Code na nuvem, que tem
  cerca de 16 GB e clona a branch do GitHub. O `scripts/cloud.sh` abre a sessão
  (`open`), manda a rodada seguinte (`say`) e recusa commit que não está no GitHub.
  O Managed Agents vira a opção para tarefa que cabe em 8 GB e é paga pelo crédito,
  em `references/managed-agents.md`, agora com o Sonnet 5.6. `setup-script.md` diz
  como escrever o comando que prepara a máquina. Saem a receita de Chromium por link
  simbólico e a menção ao Claude in Chrome. O `wait` lê a cada 30 s, e não 120.

- `stamp-out`: quatro playbooks no lugar dos parâmetros. A pessoa diz o que está
  lento com as palavras dela, e a skill escolhe entre site lento, tela ou banco
  lento, varredura completa e corrigir; sem texto, faz uma pergunta só. O `status`
  mostra a pilha e o último relatório sem mexer em nada, e o `report --save` guarda
  o texto. Antes, corrigir numa sessão nova arquivava o relatório e media tudo de
  novo. O `--fix` segue valendo. O `batch` ganha `--path`, e o `close`, `fixed`.

- `stamp-out`: skill nova, só por `/stamp-out`, que acha padrões lentos que se
  espalham num repo, prova cada um e para no relatório; com `--fix`, corrige uma
  classe por PR e deixa uma trava que reprova um erro real do passado. O
  `scripts/scan.py` acha os candidatos em TypeScript, JavaScript, Python e Rust
  pelo `ast-grep` e no catálogo do Postgres, e divide o que sobra em lotes para no
  máximo 4 agentes de leitura. O teste roda no CI com um Postgres.

- `stamp-out`: as referências passam a ser por pilha (`postgres`, `typescript`,
  `next`, `web-ui`, `python`, `rust`), e o `inventory` diz quais ler. Um
  livro-caixa (`judge`, `close`, `report`) guarda cada candidato até ele ter uma
  medida, e o relatório não fecha com um em aberto. O `live` conta as consultas de
  uma página pelo log do `auto_explain`. Índice coberto agora compara classe de
  operador, direção, `INCLUDE` e nulos; consulta reescrita só passa com as mesmas
  linhas em todas as chaves. Dois jeitos de fazer a mesma coisa só com `two-ways`.

- `browse-up`: comando `up [PORT] [--no-login]` no `dev-up.cjs`, que sobe o
  servidor e faz o login numa chamada, a partir do perfil do repo. Para na
  primeira etapa que pede decisão e imprime a linha dela por último; não roda
  o `prepare` do perfil. O `preflight` deixa de pedir lockfile quando
  `node_modules` já existe. Os passos manuais vão
  para `references/by-hand.md`, e o `SKILL.md` cai de 16,9 mil para 13,8 mil bytes.

- `browse-up`: a checagem da tela espera 1,5 s depois do reload e lista as
  respostas 4xx e 5xx com método e endereço. Antes, um erro 0,3 s depois do
  carregamento saía como tela limpa. O exemplo de ação na aba usa
  `press("Enter")` (0,16 s, contra 1,2 s do `click()`), preenche campo de
  email por `evaluate` (0,13 s, contra 2,4 s do `fill`) e espera pelo que
  muda na página. Windows, medida de layout e vigia do log
  saem do `SKILL.md` para `references/`.

- `dev-up`: comando `plan [PORT]` no `dev-up.sh`, que imprime numa chamada a
  porta, o grupo, o dono da porta e o perfil do repo; o SKILL.md começa por
  ele e usa as linhas `app_dir`, `dev`, `login`, `session`, `users` e
  `prepare` do perfil no lugar da descoberta, e grava o perfil no fim quando
  não há. Sem navegador local, pede uma vez e espera; em Code Mode diz que não
  roda e indica a `browse-up`. Depois de um `browser_batch` que falhou no
  meio de um envio, lê a página antes de repetir. As mensagens de erro do
  script dizem o próximo passo e se a ação já pode ter acontecido; um
  `login` recusado com corpo JSON que traz `code` sai como
  `LOGIN_FAILED http=N code=CODE` (usuário banido não vira ajuste de origem), e
  a referência de problemas cobre `node_modules` atrás do lockfile depois de
  um pull. Sai a comparação com o script da `browse-up`, que deixou de ser o
  mesmo arquivo.

- `browse-up`: o comando `plan [PORT]` junta porta, grupo, dono da porta e perfil
  numa chamada que sai 0 em todo caso normal, e o `SKILL.md` carrega as
  ferramentas do Browse na mesma mensagem. O login de usuário de teste passa a
  ser o comando `login` (a senha vai do seed ao app sem passar pela página),
  com a aba aberta direto na URL `open=` na partida a frio; o preenchimento de
  formulário fica só para app sem cookie ou sem endpoint JSON. A linha `login:`
  do perfil guarda o caminho e o comando do corpo (perfil antigo é convertido
  na mesma rodada), e a linha nova `prepare:` prepara um worktree novo. As
  mensagens de erro do script dizem o próximo passo e se a ação já aconteceu,
  e um `LOGIN_FAILED` traz o `code=` do JSON de erro do app (usuário
  bloqueado não é confundido com origem errada). O passo 0 só usa `ToolSearch`
  onde ele existe, e `profile` e `group` voltam ao `allowed-tools`.

- `browse-up` roda no Windows 10 e 11 nativo, além do Linux. O `dev-up.sh`
  da skill vira `scripts/dev-up.cjs`, um script Node 20+ sem dependência,
  com os mesmos comandos e as mesmas linhas de saída. A porta sai do `ss` no
  Linux e do `netstat -ano` no Windows; o serviço é a unit systemd de antes
  no Linux e, sem systemd (Windows, ou `DEV_UP_SERVICE=supervisor`), um
  supervisor em Node que reinicia a falha depois de 1 s, até 5 partidas em 10
  minutos, e loga a mesma linha `dev-up: server exited`. No Windows não há
  teto de memória (`--mem` e `--swap` são aceitos e ignorados), o `stop`
  encerra a árvore na hora e o `owner` diz `cwd=?` para servidor que a skill
  não subiu. O comando roda no Git Bash quando existe; sem ele, os
  `NOME=valor` do começo viram ambiente e o resto roda no `cmd.exe`. O
  `login` faz o POST com `node:http` e o responder de cookie é o próprio
  script, sem `curl` nem `python3`. O hook passa a ser um `node -e` que vale
  em bash, PowerShell e `cmd.exe` e nunca falha o prompt, e o
  `allowed-tools` ganha a forma `PowerShell(...)` de cada regra. A suíte vira
  `evals/browse-up-script.test.cjs` e roda em CI no `ubuntu-latest` e no
  `windows-latest` (`.github/workflows/browse-up.yml`). A `dev-up` segue com
  o `dev-up.sh` em bash, e as duas skills deixam de dividir o script.

- `dev-up`: o texto segue o uso medido em 10 execuções com aba e 40 headless.
  O login de usuário de teste passa a ser o comando `login` (2 chamadas no
  ensaio, contra mediana de 10 pelo clipboard, que disputava o clipboard com o
  usuário). O watcher deixa de ser armado por padrão: de 24 armados, 2 trouxeram
  erro real e 13 acordaram um turno ao expirar; o hook já mostra os erros no
  prompt seguinte. Ganha o ramo headless para o `agent-browser` (só servidor,
  sessão `devup-PORT`), a regra de derrubar o que a execução subiu só para
  conferir o próprio trabalho, e `mine=worktree` serve na próxima porta livre
  em vez de perguntar. Todo servidor passa pelo `serve`, protótipo também.

- `dev-up` e `browse-up`: comando novo `login PORT PATH [--type T] -- CMD`, que
  loga a aba como usuário de teste semeado sem a senha nem o token da sessão
  aparecerem em parâmetro de ferramenta ou na saída. O CMD imprime o corpo, o
  `curl` faz o POST para `http://PORT.localhost:PORT` + PATH com o `Origin` do
  app, e as linhas `Set-Cookie` da resposta vão para um responder de uma
  requisição só em `PORT.localhost:PORTA_LIVRE`, que as entrega ao navegador com
  um 302 para a raiz do app e sai (ou sai sozinho em 60 s). Cookie ignora a
  porta, então valem para o app. Saída: `LOGIN http=N cookies=N open=URL`, ou
  `LOGIN_FAILED`, `NO_COOKIE`, `CMD_FAILED` e `FREE` com exit 1. O responder
  roda em `python3`, ou em `node` quando não há `python3` que funcione. O login
  pelo clipboard levava mediana de 10 chamadas (2 a 21, 7 runs) e disputava o
  clipboard do user; o protótipo deste desenho levou 2 e logou de primeira. A
  suíte ganha um app falso com dois cookies (um HttpOnly) e confere o 302, os
  cookies literais, o segundo GET sem ninguém ouvindo, o 401, que nenhuma saída
  traz senha, corpo ou cookie, que o arquivo de headers some, o caminho do
  `node` e o login no bash 3.2.

- `dev-up` e `browse-up`: o `stop` manda SIGINT, o Ctrl-C para o qual o dev
  server é escrito, no lugar do SIGTERM. Com SIGTERM o `next dev` do crm-next
  esperava os 10 s inteiros e morria por SIGKILL (10,3 s, 2 de 2 paradas; no
  journal, 96 de 172 fins de unit em portas reais); com SIGINT a porta ficou
  livre em 0,24 a 0,29 s (3 de 3), sem restart. Um servidor que ignora os dois
  sinais continua morrendo por SIGKILL depois dos 10 s. O teto padrão de memória
  sobe de 4G para 8G (o swap fica em 1G): o crm-next ficava no teto de 4G desde
  o boot e chegou a 5,7G com teto de 8G, e o journal tem 18 oom-kills em portas
  reais.

- `dev-up-agent-browser` sai do repo. A `dev-up` e a `browse-up` seguem
  levando o mesmo `dev-up.sh`, que perde os comandos só dela (`ab`, `show`,
  `hide`, `login`, `recipe`, `dash` e `browser`), os caminhos `dev-up-ab` de
  cache, estado e configuração e o ramo dela na detecção da skill: 217 linhas a
  menos. O teste do script de cada skill agora compara a cópia da `dev-up` com a
  da `browse-up`, e o README, as descrições e os evals de gatilho deixam de
  citar a skill removida. Teste headless fica com o `agent-browser` direto.

- `dev-up`: o login de usuário de teste semeado passa a ser do agente, pelo
  clipboard (`wl-copy` ou `pbcopy` e `ctrl+v`), sem a senha virar parâmetro de
  ferramenta. Antes o passo mandava parar e apontava para a
  `dev-up-agent-browser`, que nem toda instalação tem. A descrição passa a
  indicar o `agent-browser` para teste headless.

- `browse-up`: um grupo de abas por checkout. Nenhuma das 6 sessões que usaram
  a skill passava `group`, e a extensão em `grouping: shared` juntava as abas de
  crm-next, site e corridas num grupo só. `dev-up.sh group` dá o rótulo (o nome
  do repo, mais ` · WORKTREE` num worktree), e toda aba da skill, de subagente ou
  de protótipo o leva. O desligamento fecha por grupo. O troubleshooting ganha o
  que os agentes contornaram sozinhos: a barra de depuração do navegador solta as
  abas de agente de todos os projetos no mesmo segundo (6 abas perdidas), `file:`
  bloqueado, popup de extensão sobre a página, `handoff` travando a aba e a unit
  em `oom-kill` que o `serve` recusa. Dois agentes novos subiram crm-next e
  corridas ao mesmo tempo com o texto novo: 11 e 9 chamadas até a tela logada,
  sem erro, e o Brave mostrou um grupo por projeto.

- `browse-up`: correções do run de um agente novo numa worktree, com outra
  sessão servindo o checkout principal ao mesmo tempo. `mine=worktree` não manda
  mais perguntar entre reusar e reiniciar, que eram duas formas de mexer no
  servidor da outra sessão: o agente serve na próxima porta livre. `dev-up.sh
  port` passa a dizer essa porta (`NO_PORT next=N`), contando a partir da porta
  do perfil. A regra de medir layout ganha o script pronto, com o formato de
  `browse.emulate` e o reset do viewport, que o agente errou três vezes. O smoke
  devolve o caminho do arquivo do login e o login confere o usuário na mesma
  chamada. As suítes do script escolhem portas abaixo da faixa efêmera do
  kernel. Um segundo agente novo rodou a versão corrigida: 13 chamadas do
  `SKILL.md` ao usuário logado, sem erro de ferramenta.

- `browse-up`: menos retrabalho entre runs. Um perfil por repo
  (`dev-up.sh profile`) guarda a pasta do app, o comando de dev, o endpoint de
  login e a fonte dos usuários de teste; o agente escreve o arquivo no fim do
  primeiro run e todo worktree do repo lê o mesmo. Cada checkout lembra a
  própria porta (`dev-up.sh port`), então `/browse-up` sem argumento não
  pergunta mais. O watcher deixa de ser armado por padrão: no run real ele
  expirou em 30 minutos sem evento, e o hook já mostra os erros novos do log no
  próximo prompt. `dev-up.sh gc` apaga os arquivos de portas paradas há 7 dias,
  e o desligamento chama esse comando. Os três comandos existem no script das
  três skills; só a `browse-up` os usa.

- `browse-up`: ajustes do primeiro run num projeto real. O login de usuário de
  teste passa a ir por `fetch` ao endpoint de login do app, de dentro da página:
  o envio do formulário abria o popup de salvar senha do navegador, que
  bloqueava o Browse na aba até o user fechar. O formulário fica como reserva.
  O `warn pinned port` agora é explicado pelo host: o prefixo com
  `PORT.localhost` vale mesmo quando o `.env` já aponta para a porta servida. A
  skill avisa que um app pode desligar o OAuth fora de `localhost` puro.

- `browse-up`: skill nova. É o `dev-up` com o [Browse](https://opencode.ai/product/browse)
  no lugar do Claude in Chrome, escrita depois de ler as sessões em que o
  `dev-up` rodou. A aba tem o id fixo `dev-PORT`, então saem a escolha do
  navegador, o `tab_id` no estado e o script do título, que nessas sessões
  rodou em 3 de 13 navegações e ninguém percebeu a falta. O login de usuário de
  teste passa a ser do agente: a senha vai da fonte do projeto para o formulário
  por um arquivo do Browse, sem entrar na conversa. Conta real, 2FA e captcha
  voltam para o user com `handoff`. As regras de uso da aba, que ficavam num
  arquivo de referência nunca aberto, sobem para o `SKILL.md`. Estado em
  `~/.cache/browse-up/`.

- `dev-up`, `dev-up-agent-browser` e `browse-up`: o `owner` e o `preflight` não
  tratam mais a porta do próprio Claude Code como servidor do projeto. O
  processo que roda o script escuta numa porta a partir da mesma pasta, e o
  `preflight` avisava `warn served` com essa porta em toda sessão. A regra da
  skill mandava usar essa porta sem perguntar. Um listener que é ancestral do
  script agora sai como `mine=no` no `owner` e é pulado no `preflight`. O
  `preflight` aceita `--dir DIR`, que os agentes tentaram em mais de uma sessão.

- `dev-up`: o endereço do app passa a ser `http://PORT.localhost:PORT`, na aba
  e nas variáveis de origem (`BETTER_AUTH_URL`). O cookie não separa por porta:
  dois worktrees do mesmo repo em `localhost`, cada um com o próprio banco,
  gravavam o mesmo cookie de sessão, e o login numa porta derrubava o da outra
  ou mostrava o usuário dela por um minuto. O Chrome resolve `*.localhost` para
  a própria máquina e guarda os cookies de cada host em separado.

- `dev-up` e `dev-up-agent-browser`: a unit do servidor não leva mais `$` nas
  linhas `ExecStart` e `ExecStopPost`. Um `daemon-reload` do systemd 262
  regrava a unit transitória com cada `$$` dobrado, e o bash da unit lia
  `$$DEV_UP_LOG` como o próprio PID seguido do nome: cada parada do servidor
  deixava um arquivo `<pid>DEV_UP_LOG` na pasta do app, a queda não entrava no
  log e o reinício de um comando com `$` rodava com o PID no lugar da variável.
  O comando agora fica em `PORT.cmd`, no cache, e as duas linhas chamam o
  próprio script (`_run PORT` e `_exited PORT`). O teste novo faz o
  `daemon-reload`, mata o servidor e confere a linha da queda, o reinício e a
  pasta do app.

- `agent-desktop-omarchy`: novo nome da `use-agent-desktop`, porque o modo
  visível e a instalação dos pacotes dependem do Hyprland e do Omarchy. O
  estado passa a ficar em `~/.cache/agent-desktop-omarchy/`. O `type` espera
  300 ms antes da primeira tecla: sem a espera, "Noctua" chegou como "octua" em
  4 de 8 execuções num diálogo GTK e também num app Electron; com ela, em 0 de
  8. O `key` faz a mesma espera quando a tecla leva modificador. O `SKILL.md`
  ganha o que o teste com GTK e Electron mostrou: app GTK entra no barramento
  de acessibilidade sem flag, e app Electron só entrou com
  `ACCESSIBILITY_ENABLED=1` e `--force-renderer-accessibility`. O `--size` no
  headless agora tem teste real com o `wlr-randr` 0.5.0: o print da calculadora
  saiu em 420x640.

- `use-agent-desktop`: skill nova. Usa o `agent-desktop` para ler e clicar num
  app de desktop e roda o app dentro de um compositor `cage` próprio, que tem
  teclado próprio, para o agente digitar e tirar print sem mexer no foco, no
  cursor nem no teclado do usuário. Em 24 de novembro, um teste que emprestava
  o foco à janela do app e digitava com `wtype` mandou `81/9` e Enter para o
  terminal em uso. No Hyprland 0.57.2, `send_shortcut`, `send_key_state` e
  `agent-desktop press` não chegaram a uma janela sem foco. O `scripts/cage.sh`
  tem `start`, `type`, `key`, `shot`, `status` e `stop`. O `type`, o `key` e o
  `shot` respondem `REFUSED` e saem com 3 quando o socket da sessão não é de um
  `cage` vivo ou é o `WAYLAND_DISPLAY` de quem chama. O modo padrão é headless
  e renderiza pela GPU: a sessão ociosa mediu 0% de CPU e 92 MB no `cage`. O
  `--visible` abre o `cage` como janela, flutuante e sem foco no Hyprland, e
  mediu 5,4% de CPU e 93 MB. O `--size WxH` dá à saída o formato do app, porque
  o `cage` estica o app na saída inteira e o padrão de 1280x720 deformava uma
  calculadora de 420x640. No headless o `--size` depende do `wlr-randr`; sem
  ele o `start` avisa e mantém 1280x720. O `evals/cage-script.test.sh` cobre 32
  casos com `cage`, `wtype`, `grim` e `wlr-randr` falsos.

- `dev-up-agent-browser`: a sessão headless que fecha por ociosidade volta na
  última página que mostrava, e não mais na raiz. Nos transcripts de 10 a 24 de
  novembro houve 26 avisos "had closed; reopened it at http://localhost:N/". O
  agent-browser já grava a URL da aba em `SOCKETDIR/devup-PORTA.target`, que
  fica depois que o daemon fecha. O `ab` lê esse arquivo só quando a sessão
  precisa voltar, então a chamada numa sessão viva segue com o mesmo único
  `session list`. A URL volta sem a query string, porque o agent-browser a
  descarta, e uma URL de outra origem ou um `about:blank` voltam para a raiz.
  O `show` e o `hide` de uma sessão que fechou também abrem nessa página. O
  `browser` e o `state show` diziam `alive=no` para uma sessão viva sob
  carga: o `grep -q` saía no primeiro acerto, o agent-browser morria com
  SIGPIPE ao escrever a linha seguinte, e o `pipefail` virava o acerto em
  falha (291 de 500 chamadas com um `yes` por núcleo, 0 de 500 lendo a lista
  inteira). O hook de servidor caído nomeia a skill que o script serve (`run
  /dev-up-agent-browser PORTA`), e não mais sempre `/dev-up`. O
  `references/interacting.md` aponta `scroll`, `scrollintoview`, `get box` e
  `get styles` no lugar de `js`, porque numa amostra de 938 chamadas de `js`,
  29% só rolavam a página e 26% mediam layout.

- `humanize-pt-br`: o `scripts/scan.py` ganha 23 regras para formas fixas do
  catálogo. Entram como marca "não se trata de X, trata-se de Y" e "mais do
  que X, é Y" (17), a lista negativa 18, a abertura formulaica 3, o setup
  retórico 25, a conclusão genérica 35, o hífen indevido 45 e as frases de
  chatbot 46 a 49. Entram como aviso 5, 7, 16, 26, 27, 36, 39 e 41, o staccato
  "Sem X. Sem Y." (23) e três formas do 17 ("e sim", "na verdade", "deixa de
  ser"): um juiz independente escreveu 30 frases legítimas de PR, commit e
  produto, e essas quatro regras barravam 6 delas quando eram marca. Antes o
  scan pegava 1 de 28 frases novas com marca plantada; agora acha 24 de 28. Nos
  31 `.md` do repo, fora o catálogo, as regras novas não acham nada. O formato
  e o código de saída não mudam.

- `nuvem`: o `fetch` baixa só os arquivos que a API marca `downloadable`. Os
  12 "download(s) failed" e os curl 22 com 400 de 10 a 14 de novembro eram todos
  o arquivo de apoio (`*-apoio.tar.gz`) que o próprio `start` envia. A API
  lista esse arquivo na sessão e responde 400 `file_not_downloadable`, e o
  filtro antigo pulava só o nome fixo `support.tar.gz`. O download que falha
  agora diz o código HTTP, o endpoint e a mensagem da API. A listagem segue o
  cursor `page`/`next_page` no lugar do `after_id`. O header perde o
  `files-api-2025-04-14`: a Files API saiu do beta, e em 24 de novembro cada
  GET do script deu o mesmo código com e sem ele. A cópia instalada já mandava só
  `managed-agents-2026-04-01` desde 13 de novembro. O SKILL.md diz que o
  `start` roda na sessão principal ou no coordenador do workflow, porque o
  classificador do auto mode negou o `start` de um subagente 3 vezes em 14 de
  novembro. Entra o `evals/nuvem-script.test.sh`, com um curl falso no PATH.

- Saem as skills `mobile-up` e `claude-md-prune`, a pedido do dono. Nos
  transcripts de 10 a 24 de novembro a `mobile-up` não teve nenhum uso e a
  `claude-md-prune` só rodou neste repo. As `description` da `dev-up` e da
  `dev-up-agent-browser` deixam de citar a `mobile-up`, e o README passa a
  dizer que as duas leem o nome da própria pasta.

- `dev-up-agent-browser`: quando o próprio user digita `/dev-up-agent-browser
  PORTA`, a janela abre visível (`show`), e a palavra "headless" no pedido
  mantém headless. Agente, workflow e subagente que usam a skill como prova
  seguem headless. Em 21 chamadas do user de 10 a 24 de novembro, 13 pediam
  "abre visualmente". A janela visível passa `--idle-timeout 0` em toda chamada
  e não fecha mais por ociosidade, depois de 26 avisos "had closed; reopened"
  nos transcripts. A sessão headless segue fechando em 30 minutos, e
  `DEV_UP_AB_IDLE` troca esse prazo. O daemon aplica o valor novo sem relançar o
  browser (medido: o mesmo pid e o mesmo `launchHash` antes e depois de 12 s
  parado, com `DEV_UP_AB_IDLE=5s`). Entram `login PORTA [USUÁRIO]` e
  `recipe [set 'CMD' [USUÁRIO] | rm]`. A receita de login de cada repo mora em
  `~/.config/dev-up-ab/logins/`, com a URL do `origin` como chave, e todo
  worktree e clone do repo acha a mesma. Ela guarda só um comando do projeto
  que loga sem imprimir a senha, com `{port}` e `{user}`, e recusa comando com
  senha. Sai a receita `fill @ref "$(jq ...)"`, que um hook barrou e a sessão
  isolada em worktree recusa. Sem receita, o agente pede ao user para logar na
  janela e oferece salvar uma. O `show` que falha diz o motivo do
  agent-browser e se o servidor caiu. O `FAILED` de 17 de novembro era um
  `ERR_CONNECTION_REFUSED`, porque o servidor tinha acabado de cair por OOM.

- `dev-up` e `dev-up-agent-browser`: as duas skills levam o mesmo
  `scripts/dev-up.sh`, byte a byte, e cada eval falha com `cmp` quando as
  cópias divergem. Antes eram dois scripts de 384 e 548 linhas, e toda correção
  entrava duas vezes. O script lê o nome da pasta acima de `scripts/`
  (resolvendo symlink) e escolhe por ele o cache (`~/.cache/dev-up` ou
  `~/.cache/dev-up-ab`) e a chave própria do estado (`tab_id` ou `ab_mode`).
  Na `dev-up`, `ab`, `show`, `hide`, `dash` e `browser` seguem como
  comando desconhecido, e o `state PORT show` segue sem a linha do navegador. A
  `dev-up` ganha por tabela o que a `dev-up-agent-browser` já tinha: o
  reinício em falha (`Restart=on-failure`, no máximo 5 partidas em 10 minutos)
  com a linha `dev-up: server exited` no log, no `watch` e no hook, o aviso de
  unidade viva sem porta aberta, `state PORT resume` e `logs PORT [N]`. O
  teste de bash 3.2 monta a pasta da skill, para o script achar o próprio nome.

- `dev-up-agent-browser`: o `serve` sobe a unidade com `Restart=on-failure`,
  1 s de espera e no máximo 5 partidas em 10 minutos. Nos transcripts de 10 a 24
  de novembro, o `wait` falhou 17 de 101 vezes, 15 delas porque o `next dev`
  16.4 sai com código 1 para mostrar o aviso de upgrade quando vê um agente no
  ambiente (`CLAUDECODE`, `AI_AGENT`, que o `serve` copia) e só sobe na
  repetição. O journal tem 4 `oom-kill` de unidades `dev-up-N` no mesmo
  período. As duas quedas agora voltam sozinhas, e cada uma grava no log a linha
  `dev-up: server exited result=R code=C status=S`, que o `watch` repassa, e o
  hook também quando não há watcher. O `stop` não grava linha, qualquer que
  seja o código de saída. Servidor que cai 5 vezes em 10 minutos, rápido ou
  devagar, fica parado e o `wait` dá `DIED`. O hook avisa também a unidade
  viva sem porta aberta e fica calado só no segundo do reinício. Entram `state PORT
  resume` e `logs PORT [N]`, que os agentes chamaram 6 vezes sem existir. O
  `ab PORT screenshot` cria a pasta quando o último argumento é caminho de
  imagem (sem diferenciar maiúsculas) e não seletor, depois de 36 falhas por
  pasta inexistente, e o `ab` sai com código 3 e um `ERROR` quando o próprio
  `agent-browser` não executa, no lugar de dizer que reabriu a sessão.

- `dev-up-agent-browser`: `ab PORT js '<código>'` roda o `agent-browser eval`, e
  `ab PORT js -` lê o código do stdin. Uma sessão isolada em worktree recusa
  todo comando com a palavra `eval`, então a skill e as references ensinam
  `js`. `ab PORT eval` segue funcionando.

- `dev-up` e `dev-up-agent-browser`: o `serve` sobe toda unidade com teto de
  4G de RAM (`MemoryMax`) e 1G de swap (`MemorySwapMax`). Antes o teto só
  entrava com `--mem`, e só de RAM. Em 11 de novembro de 2026, dois servidores
  `next dev` subidos sem `--mem` tinham `MemoryMax=infinity`, pico de 5,1 e 5,6
  GiB de RAM e 2,9 e 2,3 GiB de swap cada, e a máquina de 15 GiB chegou a 20 GiB
  de swap em uso. `--mem SIZE` e o novo `--swap SIZE` trocam os tetos,
  `DEV_UP_MEM` e `DEV_UP_SWAP` trocam o padrão, e `--mem none` tira os dois. O
  servidor que passa do teto morre sozinho, e o troubleshooting manda subir de
  novo com teto maior.

- `dev-up` e `dev-up-agent-browser`: a convenção do atalho mostra o caminho
  inteiro do script e manda nunca guardá-lo em variável. Nos transcripts de 14
  dias, 135 de 199 chamadas do `dev-up-agent-browser` e 27 do `dev-up` vieram
  como `S="bash ..."; $S ...`, fora do `allowed-tools`, com 8 recusas do guard
  de sessão isolada em worktree. As duas ganharam a seção `Gotchas`: caminho
  inteiro, script rodado de dentro do worktree, e a porta que o `warn pinned
  port` aponta, porque o Better Auth recusou o login do crm-next na porta 3003
  com 403 `Invalid origin`. O comando de dev leva cada variável das linhas
  `warn` apontada para a porta servida. As `description` separam a aba do
  Claude in Chrome (`dev-up`), o teste headless (`dev-up-agent-browser`) e o
  site público (`agent-browser`), e o eval de gatilho do `dev-up` ganha o
  negativo `/dev-up-agent-browser 3000`.
- `dev-up-agent-browser`: a pedido do user, o agente entra com usuário de seed
  cuja senha está num arquivo local do repo, preenchendo o campo de dentro do
  comando, sem o valor passar pelo transcript. Na `dev-up` o login continua
  com o user, porque as ferramentas da aba recebem o valor como parâmetro.
- `claude-md-prune`: a fase 3 ganha um segundo teste, "Claude gastaria muitas
  chamadas para redescobrir isto em toda sessão?". Ficam os comandos de
  verificação (teste, typecheck, lint, teste único) e o ponteiro de uma linha
  para onde algo mora quando o nome óbvio engana. A descoberta inclui
  `.claude/CLAUDE.md`, `.claude/rules/` e os arquivos de `@path`, e separa o que
  carrega no início da sessão do que carrega sob demanda. O escopo do projeto
  segue sem pergunta. A poda de memória virou seção própria. Saem a seção `Why
  this skill exists`, com três citações que a página best-practices não traz
  mais, a versão do `/doctor` e o aviso de compactação, porque o `SKILL.md`
  caiu de 13.953 para 11.915 bytes e cabe nos 5.000 tokens que voltam depois
  dela. O template do relatório foi para `references/report-template.md`. A
  contagem de linhas deixa de valer como prova do resultado. Eval de saída
  novo: `evals/fixture/` é um repo mínimo e `evals/prune-check.sh` confere que
  cada linha de `expected/keep.txt` sobrevive literal e nenhuma de
  `expected/cut.txt` fica.
- `claude-md-prune`: a descoberta cita a auto-memória por projeto em
  `~/.claude/projects/*/memory/`. Sai a seção `When to trigger`, que repetia a
  `description`, e a `description` nomeia o `claude-md-improver`.
- `humanize-pt-br`: sai a referência ao `verificador-factual`, agente que não
  existe. A lista de marcas que mais escapam ganha o comentário curto para rede
  social que reconta a fonte ou anuncia o gênero.

- Skill nova `nuvem`: manda a tarefa pesada a uma sessão do Claude Managed
  Agents, espera, baixa o patch e o traz para revisar e entregar aqui. O crédito
  mensal da API é teto: o script soma o gasto das sessões do mês e o teto das
  que ainda rodam, e recusa a sessão nova que não cabe no crédito e no limite do
  Console, ou quando não consegue ler o gasto. As notas de cada repo ficam em
  `~/.config/nuvem/`, fora da skill.
- `dev-up-agent-browser`: `browser PORT` não quebra mais quando nenhum
  navegador está configurado (sem `chrome-headless-shell` do Playwright e sem
  `AGENT_BROWSER_EXECUTABLE_PATH`). O `ab_env` desfaz a variável para a sessão
  cair no Chrome do agent-browser, e o `cmd_browser` lia ela sem default sob
  `set -u`, saindo com `unbound variable`. Ganhou uma checagem no eval.

- `dev-up-agent-browser`, atritos de uma validação com dois subagentes em
  paralelo: o `ab` desliga a checagem de versão do Chrome
  (`AGENT_BROWSER_NO_VERSION_CHECK=1`), que imprimia um aviso de CVE em todo
  launch e consultava o blog de releases do Google; o título com a porta volta
  depois de todo carregamento completo de página, não só do `open`; e a
  `interacting.md` manda esperar a navegação da SPA com `wait --url` antes do
  `get url`, que devolvia a URL antiga logo depois do clique.

- `dev-up` e `dev-up-agent-browser`: o watcher avisa cada queda do servidor.
  Antes, o laço de queda avisava `SERVER DOWN` uma vez e terminava, e o tail
  seguia vivo. Como o Restart só re-arma um watcher morto, uma segunda queda
  depois do Restart passava calada até o próximo prompt. Achado num statechart
  do fluxo e reproduzido no script.
- `dev-up-agent-browser`: um comando `ab` numa sessão que fechou por
  inatividade reabria o browser em `about:blank` e falhava com `Element not
  found`. Agora o `ab` reabre a sessão na raiz do app e avisa no stderr. O
  `show` e o `hide` perdiam o login feito numa janela que fechou por
  inatividade antes da troca. Agora eles leem o perfil da sessão fechada sem
  abrir janela (`DEV_UP_AB_NOWINDOW=1`) e levam o login para o outro modo.

- `dev-up-agent-browser`, skill nova: o `dev-up` com uma sessão do
  agent-browser por porta no lugar da aba do Claude in Chrome. Headless roda o
  `chrome-headless-shell` do Playwright, com 176 MB por sessão contra 350 MB do
  Brave e 7 a 10 ms por clique, medidos em 4 de novembro numa máquina de 16 GB.
  O script ganhou `ab` (toda chamada com as mesmas opções de launch, porque o
  agent-browser relança o browser quando duas chamadas divergem), `show` e
  `hide` (janela visível e volta, levando cookies e storage por `state save` e
  `state load`), `dash` (dashboard ao vivo) e `browser`. A janela leva a classe
  `agent-browser`; no Hyprland, uma regra com `no_initial_focus` e
  `focus_on_activate = false` manteve o foco parado em 174 amostras durante 20
  ações. O `dev-up` não muda.

- `dev-up` decide a porta sem perguntar. Processo alheio na porta pedida fica
  como está: a skill sobe na próxima porta livre e diz numa linha quem ocupa a
  pedida. No `Restart` com `via=other`, mesma regra, sem `stop --force`. O
  `preflight` ganhou a linha `warn served` quando a pasta já serve outra porta,
  e a skill passa a usar esse servidor, porque o Next 16 aceita um `next dev`
  por pasta. `owner` sai 0 com `mine=yes`, como já saía com `FREE`. Na
  auditoria de 21 de outubro foram 7 perguntas de porta e 2 servidores de outra
  sessão derrubados.

- `dev-up` ficou mais enxuto: as references caíram de 269 para 165 linhas.
  `browser-cache.md` e `coexistence.md` saíram, e as regras que valiam entraram
  no passo 4 do `SKILL.md`. O `navigate` avulso antes do primeiro
  `browser_batch` saiu, porque o batch já começa com `navigate`. Do
  `troubleshooting.md` saíram os itens repetidos do `SKILL.md` (porta fixa,
  login perdido ao trocar de porta, dependência faltando), e as references
  perderam travessões e negritos. O `dev-up.sh help` cortava o cabeçalho no
  meio da frase, e um comando desconhecido não listava o `unwatched`. Agora os
  dois imprimem o cabeçalho inteiro. A aba ganhou o prefixo `[PORTA]` no
  título, aplicado depois de cada `navigate` por um `MutationObserver` que o
  repõe quando o app troca o título numa rota SPA. Nenhuma tool renomeia o
  grupo: a extensão só usa o `displayName` do `session_scope`, que o CLI não
  manda. Um reload completo tira o prefixo até o próximo `navigate`.

- `humanize-pt-br` passou a rodar só quando o usuário digita `/humanize-pt-br`
  (`disable-model-invocation: true`). Das 142 chamadas em 141 sessões, 140
  vieram do agente, quase sempre antes de `gh pr create`. A skill ganhou
  `scripts/scan.py`, que acha travessão, meia-risca, seta e contraste de palco
  fora de código e de aspas, e avisa rótulo em negrito e Title Case, com teste em
  `evals/scan.test.sh`. O motor de 4 passos e o auto-score saíram (0 de 30
  sessões fizeram o score). No lugar das regras-mestras entrou a lista das 9
  marcas que escaparam em PRs. A não-fabricação passou a cobrir vivência,
  consequência inferida e troca de força. O registro técnico não recebe mais
  voz. O `evals/trigger-eval.json` saiu, porque a skill não dispara sozinha. Vem
  da retro de 30 sessões de 27/08 a 25/09.

- `dev-up` sobe o servidor como unidade `dev-up-PORT` do systemd do usuário,
  fora das tasks de background do Claude Code. O limite de tempo e a limpeza
  por pouca memória do Claude Code não derrubam mais o servidor. O `serve`
  passa o ambiente do shell para a unidade e retorna na hora; `--mem` vira o
  `MemoryMax` da unidade. O hook não pede mais rearme do watcher: imprime os
  erros do log desde o último prompt. O primeiro `browser_batch` começa com
  `navigate`, e um servidor com cwd apagado (worktree removido) cai sem
  pergunta, com PID e cwd no relatório. Vem da retro de 23/09 a 07/10.
  Servidores subidos pela versão anterior não estão numa unidade: aparecem
  como `via=other` e só caem com `stop PORT --force`, com o OK do user. O
  systemd-oomd ainda pode escolher a unidade sob pressão de memória, porque
  ela fica no `app.slice`; nesse caso ele mata o cgroup do servidor.

- `dev-up` ganhou `scripts/dev-up.sh`, que faz a parte mecânica: dono da porta
  pela árvore de processos, preflight de worktree, launch, espera pelo pid do
  servidor, filtro do watcher, `.state` por sessão e stop por SIGTERM. Um hook
  `UserPromptSubmit` da skill avisa quando o watcher morreu ou o servidor caiu.
  A skill ganhou a seção Restart, a sequência fixa da aba e regras para edição
  de código, browser remoto e porta fixa no `package.json`. O shutdown foi para
  `references/shutdown.md`, e o `SKILL.md` caiu de 346 para 180 linhas. Vem da
  retro de 30 sessões de 25/08 a 05/10.

- `dev-up` não desliga mais servidor, watcher e aba por conta própria ao fim
  de uma tarefa autônoma. Eles ficam de pé até o usuário pedir, também quando
  não há ninguém para responder, e o handback diz que ficaram rodando.

- `dev-up` não indica mais outra ferramenta de browser quando o `resize_window`
  falha. A largura exata se mede na própria aba, com um iframe de mesma origem.

- `dev-up` arma o Monitor com `timeout_ms: 1800000`, porque o `persistent`
  não existe no Claude Code 2.1.280 e todo Monitor expira em até 30 minutos.
  Expiração sem evento e sem prompt do usuário espera o próximo prompt para
  re-armar, e o gate do passo 5 aceita o retorno real do Monitor (issue #5).

- `mobile-up` ganhou suporte a dev client. Com `expo-dev-client` no app, os
  alvos `emulator`, `app` e `status` usam o development build no lugar do Expo
  Go: deep link `exp+<slug>`, guarda de emulador ocupado que lê o cliente em
  primeiro plano (Expo Go ou dev client) e falha rápida quando o APK instalado
  é release ou preview. Chaves novas no conf do projeto: `CLIENT`,
  `ANDROID_PACKAGE`, `EXPO_SLUG` e `AVD` (issue #3).

- README, seis correções de prosa. Abertura genérica, fórmula repetida "exists
  because", frase de sujeito duplo, tricolon do convite a fork, promessa sem
  ressalva sobre o Metro em `mobile-up`, cobertura de sintomas desatualizada em
  `mobile-up`.
- README, três links corrigidos. `othavio.com` removido por não resolver,
  `agent-bar` atualizado para `omarchy-agent-bar`, doc do `claude-in-chrome`
  apontada para a página certa da extensão.
- `.gitignore` ganhou a entrada `.DS_Store`.
- `dev-up` ganhou checagem de dono de processo antes de reusar porta ocupada,
  kill do shutdown condicionado a servidor iniciado nesta sessão e fallback
  para `lsof` quando `ss` não existe, entre outros ajustes de robustez e prosa.
- `mobile-up` ganhou `disable-model-invocation` no frontmatter, validação
  numérica de timeouts e portas, `10.0.2.2` para o alvo `emulator` e correção
  da comparação de versão do Expo Go, entre outros ajustes de robustez e prosa.
- `claude-md-prune` corrigiu a citação fabricada atribuída a Boris Cherny,
  removeu o percentual de adesão sem fonte e alinhou o template do relatório
  às categorias reais da Phase 3, entre outros ajustes.
- `humanize-pt-br` removeu o travessão dos próprios exemplos "Depois" e
  esclareceu a relação entre a exceção de amostra de autor e a regra do
  `unslop`, entre outros ajustes.

## Histórico

Retrospecto reconstruído do `git log`, sem data de release formal.

- Skill `dev-here` renomeada para `dev-up`, com endurecimento do fluxo de
  watcher e gate de Monitor.
- Skill `dev-up-setup`, redundante com `dev-up`, removida.
- Skill `code-review` de três eixos removida inteira.
- Skills reorganizadas em `skills/engineering/` e `skills/writing/`, repo
  renomeada de `othavi0/skills` para `othavi0/noctua-skills`.
- Skill `mobile-up` adicionada, cobrindo dev server, Metro e emulador Android
  para apps Expo.
- Skills `humanize-pt-br` e `claude-md-prune` adicionadas.
