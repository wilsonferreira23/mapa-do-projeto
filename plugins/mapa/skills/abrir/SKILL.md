---
name: abrir
description: Mapeia o projeto e abre, ao lado da conversa, o mapa visual dele (o que o app faz, as telas, do que é feito, como funciona, o que mudou). Faz tudo sozinho em um pedido só. Use quando a pessoa disser "mapeia meu projeto", chamar o plugin sem dizer mais nada, ou pedir para ver, entender ou visualizar o projeto, o mapa, a arquitetura ou a infra, para dar nomes às áreas ou para descrever caminhos. Also when asked in English: "map my project", "show me how this app works", or to see, understand or visualize the project, its map or its architecture.
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/mapa.py" *), Bash(python3 ${CLAUDE_PLUGIN_ROOT}/mapa.py *), Read(~/.mapa-do-projeto/**), Edit(~/.mapa-do-projeto/**), Write(~/.mapa-do-projeto/**)
---

# Mapa do projeto

A pessoa que usa este mapa não lê código. Fale de telas, áreas e do que acontece para quem usa. Cite nome de arquivo só se ela pedir.

Escreva o mapa e a mensagem final no idioma em que ela fala, português ou inglês. Em inglês, ponha `"idioma": "en"` nas notas e escreva em inglês os nomes, as frases e os exemplos; as chaves do JSON e os valores `celular` e `navegador` não mudam. O resto do mapa e os dados das fotos acompanham sozinhos. Mapa já nomeado só troca de idioma se ela pedir: reenvie tudo com `MAPA notas` e rode `MAPA fotografar PASTA todas`.

`MAPA` abaixo é `python3 "${CLAUDE_PLUGIN_ROOT}/mapa.py"`. `PASTA` é a raiz do projeto, entre aspas: a pasta da conversa, a não ser que a pessoa diga outra.

`RASCUNHO` é o arquivo que `MAPA abrir` mostra na linha "rascunho". Todo JSON vai nele: escreva com a ferramenta de escrever arquivo e passe o caminho no comando. Nunca mande JSON dentro do comando do terminal. O arquivo some depois de lido, então escreva de novo a cada envio. Rode cada comando sozinho, sem `cd` nem `&&`.

## Um pedido, o mapa inteiro

Faça os quatro passos seguidos, sem perguntar nada e sem parar para pedir confirmação. O que não der certo fica de fora e entra na mensagem final.

1. **Abrir.** Rode `MAPA abrir PASTA` (em inglês, `MAPA abrir PASTA en`). A primeira linha é o endereço. Mostre a página no navegador ao lado da conversa (`preview_start` com `url`); sem navegador embutido, dê o link. O mapa já aparece e o resto entra nele sozinho.
2. **Dar nomes.** "sem nomes ainda": siga **Dar nomes**. "nomeado, mas falta": complete com `MAPA completar PASTA RASCUNHO`, no mesmo formato e só com o que falta. O que já existe fica; jornada reenviada com o mesmo nome troca todos os passos. Área grande demais só se divide reenviando tudo com `MAPA notas`. "nomeado" sem mais nada: pule.
3. **Fotografar.** Se a resposta de `abrir` disse que há telas sem foto em dia, siga **Fotos das telas**.
4. **Contar.** Em até 4 frases curtas, sem lista e sem nome de arquivo: o que o app é, quantas áreas e telas o mapa mostra, quantas têm foto e o que ficou de fora, com o motivo. Se o mapa tiver o botão "Alertas" (`abrir` diz quantos são), diga qual é o mais grave em uma frase.

Cada área aberta mostra a própria arquitetura: telas, peças, servidor, banco e serviços. As telas são fotos; as que não puderam ser fotografadas são esboços montados com os textos, botões, campos e listas que o código declara. Diga isso se perguntarem por que não estão idênticas.

A estrutura vem do código e se atualiza a cada poucos segundos. Não releia o projeto para atualizar o mapa.

## Dar nomes

1. Rode `MAPA esqueleto PASTA`. É um resumo sem código. Trabalhe só com ele; abra um arquivo apenas quando o nome não deixar claro para que serve, e no máximo 10.
2. Escreva as notas em RASCUNHO e rode `MAPA notas PASTA RASCUNHO`.
3. A resposta lista o que não existe e o que ainda falta. Resolva com `MAPA completar PASTA RASCUNHO` até dizer "Nada falta", em no máximo 3 rodadas. Sobrando algo que não é do app, deixe.

```json
{
  "titulo": "App de troca de objetos entre pessoas",
  "resumo": "O que é o app e o que a pessoa faz nele, em 1 ou 2 frases, sem falar de tecnologia.",
  "areas": [{"nome": "Conversa e chamadas", "curta": "Combinar com a outra pessoa", "frase": "O que a pessoa consegue fazer aqui.", "arquivos": ["src/pages/Chat.tsx", "src/pages/Conversa"]}],
  "caminho": ["Anunciar", "Descobrir", "Conversa e chamadas"],
  "jornadas": [{"nome": "Publicar um item", "passos": [{"nome": "Preencher o item", "arquivos": ["src/pages/NovoItem.tsx"]}]}],
  "nomes": {"src/services/callService.ts": "Iniciar e encerrar chamadas", "t:call_sessions": "Chamadas"},
  "frases": {"src/pages/Chat.tsx": "Lista das conversas, com prévia da última mensagem."},
  "servicos": {"livekit": "Faz as chamadas de voz e vídeo"},
  "telas": ["src/features/compra/PagamentoStep.tsx"],
  "imagens": {"src/pages/Explorar.tsx": "public/marketing/explorar.webp"},
  "exemplos": {"t:items": [{"name": "Bicicleta aro 29", "category": "Esportes"}, {"name": "Violão"}], "t:call_sessions": []}
}
```

- **titulo**: a manchete do mapa, até 60 caracteres: diz o que o app é e para quem, como se explica a um amigo. Slogan não serve, e o nome do app já aparece ao lado.
- **resumo**: a primeira frase precisa bastar para quem nunca viu o app saber o que ele é e para quem.
- **areas**: 4 a 9, pelo que a pessoa faz no app, na ordem em que ela encontra. Nunca pelo tipo do arquivo: "Peças visuais", "Telas" e "Integrações" não servem. Toda tela entra em uma área; aceita pasta. O que só uma área usa entra nela sozinho, e o que várias usam vira "Base compartilhada". `curta` diz o que a pessoa faz ali, até 32 caracteres, começando por verbo. `aparelho` ("celular" ou "navegador") só quando o mapa errar: painel de administração já sai como navegador, mas o site de divulgação de um app de celular precisa ser dito.
- **caminho**: 3 a 6 nomes de áreas, na ordem de quem usa o app pela primeira vez até conseguir o que veio buscar. Sem ele, o mapa segue a primeira jornada.
- **jornadas**: 3 a 7 caminhos, com 3 a 5 passos. A primeira é o caminho principal, a razão de o app existir. Em cada passo, a tela e o que roda por trás: arquivos inteiros do esqueleto, nunca pasta, e, do banco, `t:`, `q:`, `c:` ou `b:`.
- **nomes**: 2 a 4 palavras do dia a dia para telas, as 8 peças mais usadas de cada área (a resposta aponta quais), funções do servidor, tabelas (`t:`), regras do banco (`q:`), tarefas agendadas (`c:`) e pastas de arquivos (`b:`). Diga o que faz, não como foi feito.
- **telas**: só quando uma área que a pessoa vê ficou sem tela, porque os passos ou abas dela são componentes. Liste os arquivos que ocupam a tela inteira.
- **exemplos**: os dados inventados que aparecem nas fotos. De 2 a 4 linhas para as 3 a 6 tabelas que a pessoa mais vê, com as colunas que o esqueleto lista. O que você não disser é preenchido sozinho. Tabela de aviso ou chamada em andamento fica `[]`, senão cobre as telas. Nunca use dado de gente de verdade.
- **imagens**: só para telas que o plugin não consegue fotografar. A foto real de uma tela, escolhida em "capturas possíveis" do esqueleto. Abra a imagem antes de dizer de qual tela ela é. Deixe de fora montagem, propaganda, foto de outro app e tela antiga: os textos que aparecem na foto precisam existir no arquivo da tela. Sem certeza, não ligue: o esboço resolve.
- **cor** e **escuro**: o esqueleto mostra a cor, o fundo e o ícone que achou no código. Só escreva `"cor": "#rrggbb"` ou `"escuro": true` se estiver errado ou faltando e você tiver visto a certa.
- **frases**: uma por tela. Escreva só o que o esqueleto ou o arquivo lido mostram. Na dúvida, não invente: deixe sem frase.

## Fotos das telas

`MAPA fotografar PASTA` leva até 1 minuto. Ele abre o site já montado do projeto em um navegador escondido, sem internet (só as fontes do Google), sem ler `.env` e com uma conta e dados de exemplo no lugar do servidor. Nada é instalado nem escrito no projeto, e ele só fotografa o que não tem foto ou mudou.

1. Rode e abra a imagem da folha que ele indica. Tela com aviso por cima, em branco, com erro ou que não é a do nome sai com `MAPA fotos PASTA RASCUNHO`: `{"telas": {"src/pages/Chat.tsx": null}}`.
2. Se muitas telas "levam para" outra ou mostram um aviso por cima, o app decidiu isso pelos dados. Leia no código só a regra que manda a pessoa embora, em no máximo 3 leituras, acrescente em `exemplos` as linhas que a deixam entrar (`"t:tabela": [...]`, `"q:regra"` com a resposta da regra, ou `"/api/caminho"` com a resposta do servidor próprio do app) usando `MAPA completar PASTA RASCUNHO`, e rode `MAPA fotografar PASTA` mais uma vez. Só uma. Se três leituras não bastarem, ou se faltar uma foto só, deixe o desenho: a pessoa espera o mapa, não a foto perfeita.
3. "Sem fotos novas" com um motivo: siga em frente, os desenhos ficam. Não instale dependências por conta própria; diga na mensagem final o que falta para ter as fotos.

Se a pessoa já tem fotos das telas, elas entram com `MAPA fotos PASTA RASCUNHO`: `{"exemplo": true, "telas": {"src/pages/Chat.tsx": "/caminho/chat.webp"}}`. `exemplo` diz que os dados da foto são inventados, e o mapa mostra isso.

## Depois de mudar o projeto

O plugin ouve o começo e o fim de cada pedido e guarda, fora do projeto, o texto do pedido (sem senhas nem chaves), o começo da resposta e quais arquivos mudaram. "O que mudou" mostra um pedido por vez. Se o mapa está aberto, as fotos das telas afetadas se refazem sozinhas e aparecem como antes e depois. Você não precisa rodar nada.

Se criou uma tela ou área nova, inclua nas notas com `MAPA completar PASTA RASCUNHO`. Ao explicar uma mudança, diga o que mudou para quem usa, o que mais pode ser afetado e o que não foi conferido.

"Alertas" lista tabelas sem proteção, regras de acesso abertas demais e chaves secretas no código. É o que o código e as migrações dizem: confira antes de afirmar que o banco no ar está aberto, e nunca mostre o valor de uma chave.
