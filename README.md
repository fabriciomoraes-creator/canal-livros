# 📚 Canal de livros: o robô que faz os vídeos

Este repositório faz sozinho, de graça, os vídeos do canal: cada vídeo tem
**(1)** o resumo do livro contado como filme e **(2)** uma história real que
combina com as ideias do livro, ilustrada com fotos reais livres de direitos. Cada
vídeo também gera **3 cortes verticais (Shorts)**.

Você controla tudo pelo **Telegram**, no celular. **Nada vai para o YouTube sem o seu OK.**

---

## 🗓️ Como é a semana

Vídeos na **segunda** (liderança), **quarta** e **sexta** (dá para mudar os temas no `config.yaml`).

Para um vídeo de **segunda**, por exemplo:

| Quando | O que acontece |
|---|---|
| **Sábado, 7h** | O bot manda **3 opções de livro** no Telegram. Pedidos seus da fila (`/livro`) aparecem primeiro. |
| **Sábado, até 20h** | Você toca no botão do livro que quer. Se não escolher, ele fica com a opção 1. |
| **Domingo à noite (20h–4h)** | O robô escreve o roteiro **só com o Gemini**, com calma; se o Gemini estiver sobrecarregado, tenta de novo de 2 em 2 horas. |
| **Segunda, 5h25** | Narra, cria as imagens, monta o vídeo e os cortes (~2h30 a 3h). Se o roteiro não ficou pronto à noite, a IA reserva termina o que falta e a prévia avisa quanto ela escreveu. |
| **Segunda de manhã** | Você recebe no Telegram as 3 capas, a prévia, os cortes e o texto, com **✅ Aprovar / 🔁 Refazer / 🗑 Descartar**. |
| **Depois do seu ✅** | O robô manda o link do vídeo (arquivo de ~1 GB) e o título, a descrição e as tags prontos para você publicar às 12h. |

O robô nunca repete um livro: o histórico fica em `dados/historico.json`.

---

## 📱 Comandos do Telegram

| Comando | O que faz |
|---|---|
| `/livro Nome do livro` | Coloca o livro na fila. A fila tem prioridade nas opções. |
| `/fila` | Mostra a fila. |
| `/status` | Mostra a agenda dos próximos vídeos. |
| `/opcoes` | Manda agora as opções do próximo vídeo, sem esperar o horário. |
| `/escolher 2` | Escolhe a opção 2 (o mesmo que tocar no botão). |
| `/aprovar` | Aprova o vídeo que está esperando. |
| `/refazer` | Joga o vídeo fora e faz de novo, com roteiro novo. |
| `/agora` | Produz agora o vídeo já escolhido, sem esperar as 5h25. |
| `/testar Nome do livro` | Faz um vídeo completo de teste desse livro (não publica e não conta no histórico). |

⏱️ **O bot responde em 1 a 2 minutos.** Um "porteiro" gratuito no Cloudflare (`porteiro/worker.js`)
olha o Telegram a cada minuto e acorda o robô no GitHub quando você manda algo. Ele também é o relógio
do canal (leituras a cada 2 h e a produção das 5h25). Se precisar reinstalar: **Actions → Instalar porteiro**.

🎥 **Para ver o vídeo em qualidade total:** a prévia do Telegram tem qualidade reduzida (o Telegram
limita o tamanho do arquivo). O vídeo completo fica no GitHub, em **Releases** (o link vem na mensagem).

---

## 🔧 Configuração inicial (uma vez só)

Você cria as contas e as chaves. **As chaves vão nos "Secrets" do GitHub, nunca no código.**
Para cadastrar um Secret pelo celular: abra **github.com** no navegador (no app não dá) → seu
repositório → **Settings → Secrets and variables → Actions → New repository secret**. Coloque o
**nome exatamente como está aqui** e cole o valor.

> 💡 Nenhuma destas contas pede cartão. **Não cadastre cartão em nenhuma delas**: sem cartão,
> não existe jeito de ser cobrado. No pior caso, a cota grátis acaba e o robô usa a reserva.

### 0. Permissão do robô para guardar os vídeos
No GitHub: seu repositório → **Settings → Actions → General → Workflow permissions** → marque
**Read and write permissions** → **Save**. Sem isso o robô não consegue criar a página "Releases"
com o vídeo (ele ainda guarda o vídeo como "artifact" dentro da execução, em Actions, por 14 dias).

### 1. Bot do Telegram → `TELEGRAM_TOKEN` e `TELEGRAM_CHAT_ID`
1. No Telegram, procure **@BotFather** → `/newbot` → escolha um nome e um usuário terminado em `bot`.
2. Ele responde com um token tipo `123456:ABC-...` → Secret **`TELEGRAM_TOKEN`**.
3. Procure **@userinfobot**, mande qualquer mensagem. Ele responde com o seu **Id** (um número) →
   Secret **`TELEGRAM_CHAT_ID`**.
4. Abra o seu bot e toque em **Iniciar** (senão ele não consegue falar com você).

### 2. Roteiro: Gemini → `GEMINI_API_KEY`
1. Entre em **aistudio.google.com** com a sua conta Google.
2. **Get API key → Create API key**. Copie → Secret **`GEMINI_API_KEY`**.
3. **Não ative faturamento (billing)** nesse projeto. Assim ele fica no nível gratuito.

### 3. Reserva do roteiro: Groq → `GROQ_API_KEY`
1. Entre em **console.groq.com** (dá para entrar com a conta Google).
2. **API Keys → Create API Key** → Secret **`GROQ_API_KEY`**.
Se o Gemini falhar ou a cota acabar, o robô usa o Groq sozinho.

### 4. Imagens por IA: Cloudflare → `CLOUDFLARE_ACCOUNT_ID` e `CLOUDFLARE_API_TOKEN`
✅ Você já fez esta parte durante os testes. Falta só cadastrar os dois Secrets:
1. **`CLOUDFLARE_ACCOUNT_ID`**: `9256c4d9be538ab3e5c910130fdcd301`
2. **`CLOUDFLARE_API_TOKEN`**: o token criado com o modelo **"Workers AI"**. (Se não tiver mais o
   valor, crie outro: dash.cloudflare.com → Meu perfil → Tokens de API → Criar token → modelo
   "Workers AI".) O primeiro token que você criou **não** tinha permissão para o Workers AI: pode apagar.

### 5. YouTube → `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET` e `YOUTUBE_REFRESH_TOKEN`
Esta é a parte mais chata, mas só se faz uma vez. Dá para fazer pelo navegador do celular
(use o "modo computador" do Chrome, que ajuda bastante).
1. Entre em **console.cloud.google.com** com a conta **dona do canal** → crie um projeto (ex.: "canal-livros").
2. Menu **APIs e serviços → Biblioteca** → procure **YouTube Data API v3** → **Ativar**.
3. **APIs e serviços → Tela de consentimento OAuth** (ou "Google Auth Platform"): tipo **Externo**,
   preencha o nome do app e o seu e-mail. Em **Público-alvo**, adicione o seu e-mail como usuário de
   teste e depois toque em **Publicar app** (assim a autorização não vence a cada 7 dias).
4. **Credenciais → Criar credenciais → ID do cliente OAuth** → tipo **"TVs e dispositivos de entrada limitada"**.
5. Copie o **ID do cliente** → Secret **`YOUTUBE_CLIENT_ID`** e a **Chave secreta** → Secret **`YOUTUBE_CLIENT_SECRET`**.
6. No GitHub: **Actions → Autorizar YouTube → Run workflow**. Em 1 minuto chega um código no seu
   Telegram. Abra **google.com/device**, digite o código e autorize. Se aparecer "o Google não
   verificou este app", toque em **Avançado → Continuar**: o app é seu.
7. O bot manda um código comprido → Secret **`YOUTUBE_REFRESH_TOKEN`**. Depois **apague a mensagem**.

> ℹ️ No `config.yaml`, `auditoria_aprovada: false` faz o robô, ao você aprovar, mandar no Telegram o
> link do vídeo + título, descrição e tags prontos para copiar. Quando o Google aprovar a auditoria,
> mude para `true` e a publicação fica 100% automática.

> ⚠️ **Aviso importante do YouTube:** vídeos enviados pela API de um projeto novo ("não
> verificado") ficam **travados como privados** até o Google aprovar o projeto numa
> **auditoria gratuita** (formulário "YouTube API Services – Audit and Quota Extension").
> Peça logo, porque pode levar algumas semanas. **Enquanto isso:** aprove no Telegram, baixe o
> vídeo em **Releases** e envie pelo app do YouTube, copiando título e descrição (uns 2 minutos).

---

## 🎬 Como é cada vídeo

1. **Gancho (≈15 s):** começa direto no momento mais intenso da história, sem "olá".
2. **O livro (≈10 s):** narração empolgante apresentando o livro, com o título em letras de cinema.
3. **Vinheta do canal (7 s):** o logo do Livros em Cena se desenhando em dourado, com som próprio.
4. **O filme:** parte 1, o livro contado como filme. Parte 2, a história real com fotos de verdade.
5. **Tela de inscrição (≈12 s):** uma mãozinha clica em "Inscrever-se", no sininho e no "gostei", com os sons.

Acabamento das imagens (elas ficam paradas, como fotos de cinema):
* **3 imagens por cena** (plano aberto, close e detalhe), trocando com fusão suave.
* **Clarão de luz quente** atravessando a tela em cada troca de imagem.
* **Efeitos animados** de acordo com a cena: neve, poeira na luz, brasas, chuva, fumaça.
* Granulação de filme, vinheta escura nas bordas e leve variação de luz.
* No `config.yaml`, `movimento:` aceita `"estatico"` (padrão), `"camera"` (zoom lento) ou `"3d"`
  (efeito de profundidade, precisa instalar o pacote `rembg`).
* Movimento de verdade (pessoas andando, máquinas funcionando) exige IA de vídeo paga. Fica para depois.

A vinheta e a tela de inscrição ficam prontas em `assets/`. Se mudar o nome ou o slogan do canal no
`config.yaml`, rode **Actions → Gerar vinhetas → Run workflow**.

## 🎨 Visual: as duas opções

O estilo fica no `config.yaml`, na linha `estilo:`.

* **`ia`** (padrão) → imagens cinematográficas realistas feitas pelo **FLUX.2** no Cloudflare, com
  um **prompt mestre** fixo (luz, cor, lente) + a **ficha fixa de cada personagem** + **seed** fixa.
  A parte da história real usa **fotos reais** do Wikimedia Commons, com crédito na descrição.
  Toda cena feita por IA mostra a etiqueta pequena **"Recriação ilustrativa"**, e o vídeo é marcado
  no YouTube como conteúdo sintético.
* **`svg`** → personagens desenhados (6 tons de pele, cabelos, roupas, 7 expressões, 6 poses,
  piscar, falar e gesticular). Criados sob demanda a partir da ficha. Consistência de 100%, porém
  com cara de animação explicativa, não de documentário.

**Honestidade sobre a consistência:** na opção `ia`, o mesmo personagem sai **parecido** de uma
cena para outra (mesma roupa, cabelo e acessórios), mas o rosto **varia um pouco**. É o que os
canais de documentário fazem: personagens com traços marcantes, muitas cenas de costas, em
silhueta ou em plano aberto. Na opção `svg`, ele sai **idêntico** sempre.

Se a cota grátis do Cloudflare acabar no dia, o robô tenta o Pollinations e, no pior caso, usa um
cartão escuro com o título. O vídeo nunca trava.

### Música
Se a pasta `musica/` estiver vazia, o robô **compõe uma trilha ambiente própria** a cada vídeo
(acordes suaves e notas de piano feitos por matemática, então ninguém é dono dela). Se preferir,
baixe faixas da **Biblioteca de Áudio do YouTube** (YouTube Studio → Biblioteca de áudio) e coloque
os `.mp3` em `musica/`. O robô sorteia uma faixa por vídeo.

### Voz
O padrão é o **Edge TTS** (`pt-BR-AntonioNeural`), grátis e sem conta. Para usar a voz **Orus** do
Gemini, troque `motor: "edge"` por `motor: "gemini"` no `config.yaml`. Se a cota de voz do Gemini
acabar, o robô volta sozinho para o Edge.

---

## ⏱️ Minutos grátis do GitHub (2.000 por mês)

| Tarefa | Vezes por mês | Minutos |
|---|---|---|
| Leituras do Telegram (10 por dia, ~1 min cada) | ~300 | ~300 |
| Produção de vídeo (~25 min) | ~13 | ~330 |
| Envio ao YouTube (~3 min) | ~13 | ~40 |
| **Total estimado** | | **~670 de 2.000** |

Dá para acompanhar em GitHub → Settings → Billing.

---

## ⚖️ Direitos autorais e regras do YouTube
* **Não-ficção:** o roteiro resume as **ideias** com palavras próprias, sem copiar trechos do livro.
* **Ficção:** só recontamos a história com os personagens quando a obra está em **domínio público**.
* **Imagens reais:** só do Wikimedia Commons, com licença livre (domínio público, CC0, CC BY, CC BY-SA),
  com autor e licença na descrição. **Nunca fotos de sites de notícia.**
* **Conteúdo inautêntico/produzido em massa:** por isso **você aprova cada vídeo** antes. Assista,
  peça para refazer quando não gostar e, se puder, mude algo do seu jeito.

---

## 🗂️ O que tem em cada pasta
```
config.yaml          ← tudo que dá para ajustar (grade, horários, voz, estilo visual)
canal/               ← o código do robô
  agenda.py            escolha do livro, fila, histórico
  roteiro.py           pesquisa + bíblia + roteiro em duas partes (Gemini → Groq)
  fontes.py            Wikipédia e fotos livres do Wikimedia Commons
  narracao.py          voz (Edge TTS ou Gemini)
  imagens.py           imagens por IA (Cloudflare → Pollinations) e fotos reais
  personagens_svg.py   personagens desenhados (opção svg)
  montagem.py          montagem com FFmpeg: câmera, legenda, trilha
  cortes.py            Shorts verticais e miniatura
  musica.py            trilha sonora própria
  youtube.py           envio agendado ao YouTube
  painel.py            o "cérebro" chamado pelo GitHub Actions
dados/               ← agenda, fila, histórico (o robô atualiza sozinho)
livros/<livro>/      ← roteiro, bíblia (personagens e cenários) e créditos de cada vídeo
musica/              ← suas músicas livres (opcional)
.github/workflows/   ← horários automáticos
```

**Bíblia do livro:** `livros/<livro>/biblia.json` guarda os personagens (com ficha visual e seed),
os cenários e o que já foi contado. Livros longos são escritos em várias partes, e cada parte relê
a bíblia antes, para que personagens e lugares fiquem iguais do começo ao fim.

---

## 🆘 Problemas comuns
* **O bot não responde:** espere a próxima rodada (até 2 h) ou rode Actions → Canal → Run workflow.
  Veja se você tocou em "Iniciar" no bot e se `TELEGRAM_CHAT_ID` está certo.
* **"A produção falhou":** a mensagem mostra o erro. O robô tenta de novo na manhã seguinte, ou mande `/agora`.
* **O GitHub parou de rodar sozinho:** o GitHub pausa agendamentos de repositórios sem atividade
  há 60 dias. O robô grava a agenda no repositório, o que normalmente evita isso. Se acontecer:
  Actions → Canal → "Enable workflow".
* **Mudar horário ou dias:** edite o `config.yaml` (grade e horários) e os `cron` em
  `.github/workflows/canal.yml` (estão em horário UTC, que é o horário de Brasília + 3 h).
