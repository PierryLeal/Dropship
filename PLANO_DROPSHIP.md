# PLANO DROPSHIP — Mercado Livre + Dropi
> Guia prático semanal. Automação cuida da execução; você cuida da estratégia.

---

## REGRA DE OURO — O que automatizar e o que não automatizar

| Tarefa | Modo | Por quê |
|---|---|---|
| Pesquisa de produto vencedor | **Manual** | Intuição de tendência, olho no TikTok/ML |
| Escolher categoria / nicho | **Manual** | Erro de nicho = nenhuma venda, não importa a automação |
| Responder mensagens de compradores | **Manual** | Reputação no ML depende disso — nunca automatize |
| Analisar o que está vendendo | **Manual** | Você decide escalar ou pausar |
| Buscar produtos no Dropi | **Automático** | Scraper coleta 200+ produtos por sessão |
| Avaliar margem e pontuar produtos | **Automático** | Agente scoring + Claude AI |
| Publicar no Mercado Livre | **Automático** | Agent publica a cada 8h |
| Atualizar preços com custo do fornecedor | **Automático** | Sync a cada 6h |
| Processar pedidos recebidos | **Automático** | A cada 30min |
| Notificar nova venda / produto | **Automático** | Telegram em tempo real |

---

## TUTORIAL: Como popular sua loja (passo a passo)

### Pré-requisitos (já feitos)
- [x] Conta ML conectada (OAuth configurado)
- [x] Sessão Dropi salva (`dropi_session.json`)

---

### PASSO 1 — Escolha o nicho certo antes de publicar qualquer coisa

**A regra dos 5** — produto bom passa em pelo menos 4:

- [ ] Resolve um problema visual e óbvio (dá pra mostrar em 1 foto)
- [ ] Sem questão de tamanho ou cor crítica → menos devolução
- [ ] Difícil de achar em supermercado / loja de bairro
- [ ] Preço entre R$40 e R$150 (compra por impulso)
- [ ] Já tem concorrentes com vendas no ML (mercado existe)

**Exemplos que passam nos 5 critérios:**
- Mopi / Rodinho de silicone para vidro
- Suporte veicular magnético para celular
- Organizador de gaveta modular
- Escova elétrica de limpeza multiuso
- Cortador de legumes com mandolin
- Porta-temperos giratório para cozinha
- Luva descascador de alho
- Kit cuidados para pet (cortador de unhas + escova)

**Exemplos que NÃO passam (evite agora):**
- Roupas — devolução por tamanho destrói reputação no ML
- Eletrônicos genéricos — concorrência de preço impossível
- Produtos frágeis — risco de transporte alto

---

### PASSO 2 — Pesquise antes de configurar o agente (30min semanais)

1. Acesse o **Mercado Livre** > escolha uma categoria (ex: Casa e Jardim)
2. Filtre por **"Mais vendidos"** ou **"Melhores avaliados"**
3. Para cada produto interessante, anote:
   - Nome exato do produto
   - Preço médio dos concorrentes
   - Quantas vendas tem o mais vendido
4. Verifique se existe no **Dropi** (`https://app.dropi.com.br/marketplace/importar`)
5. Se existir com margem > 40%, ele é candidato

---

### PASSO 3 — Atualizar as palavras-chave do agente

Abra [automation/tasks.py](automation/tasks.py) e edite a lista de keywords do Dropi (linha ~253):

```python
# MUDE ISSO para os produtos que você pesquisou:
dropi_keywords_override = [
    "mopi",
    "suporte celular",
    "organizador gaveta",
    "escova eletrica limpeza",
    "cortador legumes",
]
```

> **Dica:** Quanto mais específico o keyword, mais relevante o produto encontrado.

---

### PASSO 4 — Rodar o agente (publicação automática)

**Opção A — Via dashboard (recomendado):**
1. Execute: `python main.py`
2. Acesse: `http://localhost:8000`
3. Clique em **"Rodar Agente de Seleção"**
4. Aguarde ~3 minutos
5. Confira no ML: `mercadolivre.com.br > Meus anúncios`

**Opção B — Linha de comando (teste rápido):**
```bash
venv/Scripts/python dropi_dryrun.py   # Só mostra — NÃO publica
```

**Opção C — Automático (depois que estiver funcionando):**
O scheduler já está configurado para rodar a cada 8h quando o servidor está ativo.

---

### PASSO 5 — Por que anúncios ficam inativos no ML?

Causas mais comuns e como resolver:

| Causa | Solução |
|---|---|
| **Conta não verificada** | ML > Minha conta > Verificar identidade (CPF + foto) |
| **MercadoPago não ativo** | Acesse mercadopago.com.br e complete o cadastro |
| **Categoria errada** | ML rejeita produto em categoria incompatível — o agente usa busca automática de categoria |
| **Imagem faltando** | Sem imagem = anúncio pausado automaticamente pelo ML |
| **Descrição muito curta** | ML exige mínimo de conteúdo — já configurado no sistema |
| **Token ML expirado** | Execute: `http://localhost:8000/auth/ml` para renovar |

**Para ativar anúncios pausados em lote:**
1. ML > Meus anúncios > Pausados
2. Selecionar todos > Ativar

---

### PASSO 6 — Otimizar títulos (aumenta visualizações 2-3x)

O ML é um motor de busca. Título bom = mais views.

**Fórmula do título:**
```
[Produto principal] + [característica principal] + [benefício] + [quantidade/tamanho]

Exemplo ruim:  "Rodinho de Piso"
Exemplo bom:   "Rodinho Mopi Silicone Limpeza Vidro Espelho Sem Riscar 45cm"
```

**Dicas:**
- Use palavras que o comprador digitaria no ML
- Máximo 60 caracteres
- Não use maiúsculas em tudo (penaliza no ranking)
- Inclua a principal característica diferenciadora

---

## CHECKLIST SEMANAL

### Segunda-feira (30 min) — Pesquisa

- [ ] Abrir ML > categoria mais vendidos → anotar 3-5 produtos com >500 vendas
- [ ] Verificar se produtos existem no Dropi
- [ ] Atualizar keywords em `automation/tasks.py` se necessário
- [ ] Checar mensagens de compradores no ML

### Terça-feira (15 min) — Publicação

- [ ] Executar `python main.py` e abrir dashboard
- [ ] Clicar "Rodar Agente de Seleção"
- [ ] Conferir no ML se anúncios foram criados
- [ ] Ativar os que estiverem pausados

### Quarta-feira (10 min) — Revisão de título

- [ ] Ver quais anúncios têm 0 visualizações
- [ ] Melhorar o título (fórmula acima)
- [ ] Verificar se foto está boa (zoom no produto, fundo branco preferível)

### Quinta-feira (10 min) — Monitoramento

- [ ] Dashboard > Analytics: quais produtos têm mais views?
- [ ] Verificar se tem pedido aguardando processamento
- [ ] Checar Telegram: recebeu alguma notificação de venda?

### Sexta-feira (15 min) — Estratégia

- [ ] Quais produtos venderam essa semana?
- [ ] Quais tiveram cliques mas sem venda? (problema de preço ou confiança)
- [ ] Algum concorrente mudou preço? Ajustar se necessário
- [ ] Produto novo interessante para pesquisar na semana seguinte?

---

## MÉTRICAS PARA ACOMPANHAR (Dashboard)

| Métrica | O que significa | Ação se baixo |
|---|---|---|
| **Visualizações** | Título/categoria correto | Melhorar título |
| **Conversão (views → venda)** | Preço e descrição | Baixar preço ou melhorar foto |
| **Taxa de resposta** | Você respondeu mensagens? | Responder em até 1h |
| **Reputação ML** | Saúde geral da conta | Resolver devoluções imediatamente |
| **Margem real** | Lucro líquido após comissão ML | Renegociar preço ou trocar produto |

**Comissão ML a considerar no preço:**
- Clássico (gold_special): ~12% + R$6 fixo por venda
- O sistema já aplica markup 2.5x que cobre isso com margem

---

## PRÓXIMOS PASSOS

- [ ] Configurar Telegram: `python main.py telegram-setup`
- [ ] Verificar conta ML (CPF + MercadoPago)
- [ ] Fazer pesquisa manual de 5 produtos (regra dos 5)
- [ ] Atualizar keywords no agente
- [ ] Publicar primeiro lote real
- [ ] Analisar resultado após 7 dias

---

## REFERÊNCIAS RÁPIDAS

```bash
# Iniciar sistema completo
python main.py

# Teste sem publicar
venv/Scripts/python dropi_dryrun.py

# Renovar sessão Dropi (a cada 30 dias)
python main.py dropi-setup

# Configurar Telegram
python main.py telegram-setup

# Dashboard
http://localhost:8000

# ML: Meus anúncios
https://www.mercadolivre.com.br/vendas/produtos
```
