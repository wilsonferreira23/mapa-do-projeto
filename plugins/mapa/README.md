# Mapa do projeto

[English](README.en.md)

Um mapa visual do seu app, ao lado da conversa com o Claude. Ele mostra as telas, as áreas, o que roda por trás e o que cada pedido mudou. Foi feito para quem cria com IA e não lê código.

[Ver um mapa de exemplo](https://wilsonferreira23.github.io/mapa-do-projeto/)

## Instalar

Você precisa do Claude Code atualizado (`claude update`), do git e do Python 3. Para as fotos das telas, precisa também do Chrome, Chromium, Edge ou Brave. Foi testado só no Mac.

Abra o Terminal e rode os dois comandos, um de cada vez:

1. Diga ao Claude Code onde o plugin está:

   ```
   claude plugin marketplace add wilsonferreira23/mapa-do-projeto
   ```

2. Instale:

   ```
   claude plugin install mapa@mapa-do-projeto
   ```

Depois, abra uma conversa nova.

## Usar

Na conversa do seu projeto, escreva:

> mapeia meu projeto

O Claude abre o mapa, dá nome às áreas, tira as fotos das telas e conta o que encontrou. No aplicativo do Claude, o mapa abre ao lado da conversa. No Terminal, você recebe um link.

Depois disso, o mapa acompanha o projeto sozinho. Em "O que mudou" ficam os seus pedidos, com o antes e depois das telas quando há fotos.

## Alertas de segurança

O mapa avisa quando acha uma chave secreta escrita no código, ou uma tabela que as regras do projeto deixam aberta para quem não devia. Ele não vê todos os problemas. Não ter alerta não quer dizer que o app está seguro.

## O que ele guarda, e onde

Tudo fica no seu computador, na pasta `.mapa-do-projeto`, dentro da sua pasta de usuário. Para cada projeto que você mapeou:

- os nomes e as frases do mapa;
- um resumo do que foi lido no código;
- a foto atual de cada tela e a anterior;
- os últimos 60 pedidos: o começo do que você escreveu, o começo da resposta e os nomes dos arquivos que mudaram. O que parece senha ou chave é trocado por `•••`, mas esse filtro pode falhar.

Projeto sem mapa não tem nada guardado.

## O que ele nunca faz

- Não escreve nada dentro do seu projeto.
- Não instala nada.
- Não abre os arquivos `.env`, onde costumam ficar as senhas.
- Não mostra o mapa na internet. A página só abre no seu computador e se desliga depois de 1 hora sem uso.
- Não usa os dados de verdade do seu app nas fotos. As pessoas e os textos que aparecem são inventados.

Duas coisas para saber. Para dar os nomes, o Claude lê um resumo do projeto, como em qualquer conversa com ele. E, ao tirar as fotos, o navegador escondido só sai para a internet para buscar as letras do Google Fonts.

## O que ainda não cobre

- Apps feitos em Next e apps nativos de celular: as telas aparecem como desenho, não como foto.
- Projeto sem versão montada e sem as dependências instaladas: também fica com desenho.
- Quem pode ver ou mudar cada tabela vem dos arquivos de migração do projeto. O banco que está no ar não é consultado.
- O antes e depois aparece quando o mapa está aberto e o app monta neste computador, no máximo em 8 telas por pedido. Cada tela guarda só a última mudança.
- Se duas conversas mexem no mesmo projeto ao mesmo tempo, as mudanças de uma podem aparecer no pedido da outra.

## Apagar tudo

1. Tire o plugin:

   ```
   claude plugin uninstall mapa@mapa-do-projeto
   claude plugin marketplace remove mapa-do-projeto
   ```

2. Apague a pasta `.mapa-do-projeto`, dentro da sua pasta de usuário. Ela é escondida: no Finder, aperte Command, Shift e ponto para ver.

O seu projeto continua como estava.

A letra do mapa é a [Plus Jakarta Sans](https://github.com/tokotype/PlusJakartaSans), sob a licença [SIL Open Font License 1.1](https://scripts.sil.org/OFL).
