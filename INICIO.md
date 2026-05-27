# Guia de Inicio — Dropship Automation

> Siga esta ordem. Cada passo leva em média 10-15 minutos.
> Ao final, o sistema vai rodar sozinho — você só acompanha o lucro.

---

## Antes de tudo: abra o arquivo `.env`

O arquivo `.env` fica em `c:\Projetos\Dropship\.env`

Se ele não existir ainda, copie o exemplo:
```
copy .env.example .env
```

Abra o `.env` em qualquer editor de texto (Bloco de Notas, VS Code, etc).
Você vai preencher os campos ao longo deste guia.

---

## PASSO 1 — Mercado Livre (canal principal de vendas)

**Por que primeiro:** É de longe o maior marketplace do Brasil. Tráfego orgânico gratuito, funciona com CPF, paga via PIX.

### 1.1 — Criar conta de vendedor

1. Acesse: **https://www.mercadolivre.com.br**
2. Clique em **"Crie a sua conta"** (canto superior direito)
3. Escolha **"Conta pessoal"** (CPF é suficiente para começar)
4. Preencha: nome completo, CPF, e-mail, celular, senha
5. Confirme o e-mail que o ML vai enviar

> Depois de criar a conta, vá em:
> **Minha conta → Dados pessoais** e complete tudo (endereço, etc.)

### 1.2 — Conta bancária para receber ✅ JÁ RESOLVIDO

Se você já tem conta no **Mercado Pago**, está pronto. O ML e o Mercado Pago são a mesma conta — o dinheiro das suas vendas cai direto lá.

> **Prazo de pagamento:** O ML libera o valor **14 dias após a entrega confirmada** pelo cliente. Você saca quando quiser via transferência ou PIX pelo próprio app Mercado Pago.

### 1.3 — Criar aplicação de desenvolvedor (para o sistema automatizar)

1. Acesse: **https://developers.mercadolivre.com.br**
2. Faça login com sua conta ML
3. Clique em **"Criar aplicação"**

**Tela 1 — Informações básicas** (já viu essa tela):

| Campo | O que colocar |
|---|---|
| Nome | `Dropship Auto` |
| Nome curto | `DropshipAuto` |
| Descrição | `Sistema de dropshipping automatizado` |
| Propósito | `Negócios` |
| Quantos usuários | `1 a 10 usuários` |
| Logotipo | Envie qualquer imagem .png |

Clique em **"Continuar"**.

**Tela 2 — Configuração e scopes** (tela atual do seu print):

**URI de redirect** — apague o que está lá e coloque exatamente:
```
https://httpbin.org/anything
```

**Fluxos OAuth** — marque os três:
- ✅ Authorization Code
- ✅ Client Credentials
- ✅ Refresh Token ← marque esse também

**PKCE:** deixe desmarcado

**Negócios:** marque ✅ Mercado Livre (deixe VIS desmarcado)

**Permissões** — clique no dropdown de cada uma e selecione:

| Permissão | Selecionar |
|---|---|
| Usuários | `Leitura e escrita` |
| Comunicações pré e pós-vendas | `Leitura e escrita` |
| Publicação e sincronização | `Leitura e escrita` ← obrigatório |
| Publicidade de um produto | `Sem acesso` |
| Faturamento de uma venda | `Leitura e escrita` ← obrigatório |
| Métricas do negócio | `Leitura` |

Clique em **"Criar aplicação"**.

4. Na página da aplicação criada, copie:
   - **App ID** → é o seu `ML_CLIENT_ID`
   - **Secret key** (clique em "mostrar" se estiver oculta) → é o seu `ML_CLIENT_SECRET`

### 1.4 — Preencher no `.env`

```
ML_CLIENT_ID=cole_o_App_ID_aqui
ML_CLIENT_SECRET=cole_o_Secret_key_aqui
ML_ACCESS_TOKEN=      ← deixe em branco (preenchido no passo 1.5)
ML_REFRESH_TOKEN=     ← deixe em branco
```

### 1.5 — Conectar o sistema à sua conta ML (após iniciar o servidor)

> Faça isso depois do Passo 6 (instalar e iniciar o servidor)

1. Com o servidor rodando, acesse: **http://localhost:8000/auth/ml**
2. Você vai ser redirecionado para o ML — clique em **"Permitir"**
3. O ML vai te mandar para o site **httpbin.org** — vai aparecer um JSON na tela
4. Nesse JSON, procure `"code":` e copie o valor entre aspas (algo como `TG-123abc...`)
5. Acesse: **http://localhost:8000/onboarding**
6. Cole o código no campo "Código ML" e clique em "Conectar"
7. Pronto — token salvo, sistema conectado à sua conta

---

## PASSO 2 — Dropi (fornecedor com estoque no Brasil)

**Por que Dropi e não AliExpress para o ML:** O ML penaliza vendedores com entrega lenta.
O Dropi tem estoque físico no Brasil → entrega em 3-7 dias → sua reputação fica boa → ML mostra seus produtos para mais pessoas.

### 2.1 — Criar conta

1. Acesse: **https://dropi.com.br**
2. Clique em **"Cadastre-se"** ou **"Começar grátis"**
3. Preencha: nome, e-mail, senha, CPF, celular
4. Confirme o e-mail

### 2.2 — Pegar o token da API

1. Faça login no Dropi
2. Clique no seu nome/foto no canto superior direito → **"Minha Conta"**
3. No menu lateral, procure **"Integrações"** ou **"API"**
4. Clique em **"Gerar token"** ou **"Criar chave de API"**
5. Copie o token gerado

### 2.3 — Preencher no `.env`

```
DROPI_API_TOKEN=cole_o_token_aqui
```

> **Nota:** Se o Dropi pedir para você escolher um plano, o plano gratuito já tem acesso à API.

---

## PASSO 3 — Telegram (alertas no celular)

**Por que:** Você vai receber no celular: "Novo pedido! Lucro: R$ 87,40" em tempo real.
Sem isso, você só descobre as vendas quando entrar no dashboard.

### 3.1 — Criar o Bot

1. Abra o Telegram no celular ou acesse: **https://web.telegram.org**
2. Na barra de busca, pesquise: **@BotFather**
3. Clique no BotFather (tem um ícone azul oficial)
4. Clique em **"Iniciar"** ou **"Start"**
5. Digite e envie: `/newbot`
6. O BotFather vai perguntar o **nome** do bot → escreva: `Dropship Alertas`
7. Vai perguntar o **username** (deve terminar em "bot") → escreva: `dropship_alerta_bot` (se não estiver disponível, tente adicionar números: `dropship_alerta_123_bot`)
8. O BotFather vai te enviar uma mensagem com o **TOKEN** — parece assim:
   ```
   123456789:ABCDefGhIJKlmNoPQRsTUVwXyZ
   ```
9. Copie esse token inteiro

### 3.2 — Pegar seu Chat ID

1. Na busca do Telegram, pesquise: **@userinfobot**
2. Clique nele e clique em **"Iniciar"**
3. Ele vai te responder com suas informações, incluindo o **Id:** (um número, ex: `987654321`)
4. Copie esse número — é o seu `TELEGRAM_CHAT_ID`

### 3.3 — Ativar o bot

1. Na busca do Telegram, pesquise pelo username do bot que você criou (ex: `@dropship_alerta_bot`)
2. Clique nele e clique em **"Iniciar"**

> **Importante:** Você precisa iniciar uma conversa com o bot antes, senão ele não consegue te enviar mensagens.

### 3.4 — Preencher no `.env`

```
TELEGRAM_BOT_TOKEN=123456789:ABCDefGhIJKlmNoPQRsTUVwXyZ
TELEGRAM_CHAT_ID=987654321
```

---

## PASSO 4 — AliExpress Affiliate (fornecedor internacional)

**Quando usar:** Para produtos no TikTok Shop e Shopify, onde o cliente aceita prazo de entrega maior (15-30 dias).
**Custo:** Gratuito.

### 4.1 — Criar conta de afiliado

1. Acesse: **https://portals.aliexpress.com**
2. Clique em **"Sign Up"** → crie com e-mail ou Google
3. Preencha os dados e confirme o e-mail

### 4.2 — Criar uma aplicação

1. Faça login no portal
2. Clique em **"My Apps"** → **"Create App"**
3. Preencha o nome da aplicação (ex: "Dropship Auto")
4. Em "App Type", selecione **"Web App"**
5. Salve e copie:
   - **App Key** → é o `ALIEXPRESS_APP_KEY`
   - **App Secret** → é o `ALIEXPRESS_APP_SECRET`

### 4.3 — Pegar o Tracking ID

1. No menu, vá em **"Promotion" → "Links"**
2. Copie seu **Tracking ID** (algo como `default` ou um código seu)

### 4.4 — Preencher no `.env`

```
ALIEXPRESS_APP_KEY=cole_o_App_Key_aqui
ALIEXPRESS_APP_SECRET=cole_o_App_Secret_aqui
ALIEXPRESS_TRACKING_ID=default
```

> **Sem isso, o sistema funciona em MODO DEMO** — importa produtos fictícios para você testar. Não é bloqueante para começar.

---

## PASSO 5 — TikTok Shop (canal orgânico viral)

**Quando fazer:** Pode fazer junto com o ML ou depois das primeiras vendas.
**Por que:** Vídeos virais geram vendas sem custo de anúncio.

### 5.1 — Criar conta de vendedor

1. Acesse: **https://seller-br.tiktok.com**
2. Clique em **"Registrar agora"**
3. Escolha **"Vendedor Individual"** (CPF aceito)
4. Preencha: e-mail, senha
5. Vá em **"Verificação de identidade"** e envie foto do seu RG ou CNH
   - Frente e verso do documento
   - Selfie segurando o documento
6. Aguarde aprovação (geralmente 1-2 dias úteis)

### 5.2 — Cadastrar conta bancária

1. No Seller Center, vá em **"Finanças" → "Dados bancários"**
2. Adicione sua conta bancária ou chave PIX para recebimento

### 5.3 — Criar app de desenvolvedor

1. Acesse: **https://partner.tiktokshop.com**
2. Clique em **"Register"** e crie conta de parceiro
3. No painel, clique em **"My Apps" → "Create App"**
4. Preencha:
   - **App Name:** Dropship Auto
   - **App Type:** Web App
   - **Redirect URI:** `http://localhost:8000/auth/tiktok/callback`
   - **Scopes:** product, order, logistics
5. Salve e copie:
   - **App Key** → `TIKTOK_APP_KEY`
   - **App Secret** → `TIKTOK_APP_SECRET`
6. Para o `TIKTOK_ACCESS_TOKEN`, vá em **"Auth" → "Generate Token"** e autorize com sua conta de vendedor

### 5.4 — Preencher no `.env`

```
TIKTOK_APP_KEY=cole_aqui
TIKTOK_APP_SECRET=cole_aqui
TIKTOK_ACCESS_TOKEN=cole_aqui
TIKTOK_SHOP_ID=cole_o_id_da_sua_loja
```

> Para encontrar o `TIKTOK_SHOP_ID`: no Seller Center → **"Minha loja" → "Informações da loja"** → copie o ID numérico.

---

## PASSO 6 — Instalar e iniciar o sistema

### 6.1 — Instalar dependências (primeira vez)

Abra o **Prompt de Comando** (cmd) na pasta `c:\Projetos\Dropship` e rode:

```cmd
setup.bat
```

Isso cria o ambiente virtual e instala tudo automaticamente.

### 6.2 — Iniciar o servidor

```cmd
venv\Scripts\python main.py
```

Você verá:
```
=============================================
     DROPSHIP AUTOMATION
=============================================
Dashboard: http://localhost:8000
API Docs:  http://localhost:8000/docs
```

### 6.3 — Autorizar o Mercado Livre

Com o servidor rodando, abra o navegador e acesse:

**http://localhost:8000/auth/ml**

Você será redirecionado para o ML, clique em **"Permitir"**. O token é salvo automaticamente.

### 6.4 — Verificar tudo no dashboard

Acesse: **http://localhost:8000/onboarding**

Você vai ver uma checklist com o status de cada integração (verde = configurado, cinza = pendente).

---

## PASSO 7 — Importar os primeiros produtos

Com tudo configurado, acesse o dashboard:

**http://localhost:8000**

Clique em **"Importar Produtos"** e deixe as palavras-chave padrão ou coloque as suas.

O sistema vai:
1. Buscar produtos no Dropi e AliExpress
2. Calcular o preço de venda automaticamente (markup 2.5x)
3. Publicar no Mercado Livre, TikTok Shop e Shopify ao mesmo tempo

---

## Como o sistema roda sozinho depois disso

| Horário / Intervalo | O que acontece automaticamente |
|---|---|
| A cada 1 hora | Atualiza a cotação do dólar |
| A cada 12 horas | Importa novos produtos |
| A cada 6 horas | Verifica se o custo dos produtos mudou e atualiza preços |
| A cada 30 minutos | Captura novos pedidos e encaminha ao fornecedor |
| A cada 2 horas | Busca rastreios e notifica o cliente |
| Todo dia às 02:00 | Ajusta preços de produtos sem venda |
| Todo dia às 23:50 | Envia relatório de lucro no Telegram |

---

## Arquivo `.env` completo (referência final)

Depois de todos os passos, seu `.env` deve estar assim:

```env
# MERCADO LIVRE
ML_CLIENT_ID=123456789
ML_CLIENT_SECRET=AbCdEfGhIjKlMnOp
ML_ACCESS_TOKEN=APP_USR-123...   ← preenchido automaticamente
ML_REFRESH_TOKEN=TG-123...       ← preenchido automaticamente

# DROPI
DROPI_API_TOKEN=drp_live_xxxxxxxxxxx

# TELEGRAM
TELEGRAM_BOT_TOKEN=123456789:ABCDefGhIJKlmNoPQRsTUVwXyZ
TELEGRAM_CHAT_ID=987654321

# ALIEXPRESS (opcional no início)
ALIEXPRESS_APP_KEY=1234567
ALIEXPRESS_APP_SECRET=abcdefghijk
ALIEXPRESS_TRACKING_ID=default

# TIKTOK SHOP (opcional no início)
TIKTOK_APP_KEY=xxxxxxxx
TIKTOK_APP_SECRET=xxxxxxxx
TIKTOK_ACCESS_TOKEN=xxxxxxxx
TIKTOK_SHOP_ID=7123456789

# DSers (opcional - para AliExpress order fulfillment)
DSERS_API_TOKEN=

# SHOPIFY (opcional - se quiser loja própria)
SHOPIFY_SHOP_URL=
SHOPIFY_ACCESS_TOKEN=

# Não mude os valores abaixo
DATABASE_URL=sqlite:///./dropship.db
DEFAULT_MARKUP=2.5
MIN_PROFIT_MARGIN=0.30
USD_TO_BRL=5.70
PRODUCT_SYNC_INTERVAL=21600
ORDER_CHECK_INTERVAL=1800
PRICE_UPDATE_INTERVAL=86400
```

---

## O que fazer depois da primeira venda

1. **Confira o pedido** no dashboard → `/orders`
2. **O sistema já encaminhou** para o Dropi automaticamente
3. **O Dropi envia** para o cliente em 3-7 dias
4. **O ML libera o pagamento** 14 dias após entrega confirmada
5. **Você saca via PIX** na hora que quiser

---

## Dúvidas frequentes

**O sistema precisa ficar ligado o tempo todo?**
Sim, o computador precisa estar ligado para o scheduler rodar. Para rodar 24/7 sem depender do seu PC, hospede em um servidor na nuvem (Google Cloud, Oracle Cloud Free Tier — ambos têm plano gratuito que aguenta esse sistema).

**E se o fornecedor ficar sem estoque?**
O sistema marca o produto como "sold_out" e pausa o anúncio no ML automaticamente durante a sincronização de 6 em 6 horas.

**E se o cliente reclamar?**
No ML, responda pelo próprio chat do Mercado Livre. Para 90% dos casos (onde está o produto?) você responde com o código de rastreio que o sistema já tem no banco de dados. Acesse `/orders` e copie o tracking code.

**Quanto tempo até a primeira venda?**
Depende do nicho e do algoritmo do ML. Em média, produtos novos de categorias com demanda aparecem em busca em 24-48h. As primeiras vendas geralmente aparecem em 3-7 dias.

---

## Resumo rápido (ordem de prioridade)

```
[  ] 1. Criar conta ML vendedor        → mercadolivre.com.br
[  ] 2. Criar app ML desenvolvedor     → developers.mercadolivre.com.br
[  ] 3. Preencher ML_CLIENT_ID e ML_CLIENT_SECRET no .env
[  ] 4. Criar conta Dropi              → dropi.com.br
[  ] 5. Preencher DROPI_API_TOKEN no .env
[  ] 6. Criar bot Telegram             → t.me/BotFather
[  ] 7. Preencher TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID no .env
[  ] 8. Rodar: setup.bat
[  ] 9. Rodar: venv\Scripts\python main.py
[  ] 10. Acessar: http://localhost:8000/auth/ml  (autorizar OAuth)
[  ] 11. Acessar: http://localhost:8000  (importar primeiros produtos)
```

Tempo total estimado: **1 hora e meia** do zero até os primeiros produtos publicados no ML.
