# -*- coding: utf-8 -*-
# Dry-run completo: CJ + Dropi → agente de selecao → nenhum produto publicado.
# Execute: venv/Scripts/python full_dryrun.py
import logging
import sys

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)

from config import settings
from suppliers.cj_dropshipping import CJDropshippingClient
from agents.product_selector import ProductSelectorAgent
from pricing.engine import PricingEngine

print("\n" + "=" * 65)
print("  FULL DRY-RUN — CJ + Dropi, NADA sera publicado")
print("=" * 65 + "\n")

pricing = PricingEngine()
candidates = []

# --- CJ Dropshipping (armazem China, produtos leves) ---
print("[1/4] Buscando produtos CJ Dropshipping...")
cj = CJDropshippingClient(settings.cj_email, settings.cj_api_key)
if cj._demo_mode:
    print("      DEMO MODE — configure CJ_EMAIL e CJ_API_KEY no .env")
else:
    cj_keywords = [
        "car phone holder magnetic",
        "pet hair removal glove",
        "led ring light mini",
        "electric nail drill",
        "mini fan portable",
    ]
    for kw in cj_keywords:
        found = cj.search_products(keyword=kw, min_price_usd=2.0, max_price_usd=18.0, page_size=8)
        candidates += found
        print(f"      CJ '{kw}': {len(found)} produtos")

print(f"      CJ total: {len(candidates)} candidatos\n")

# --- Dropi (fornecedor nacional, entrega 3-7 dias) ---
print("[2/4] Verificando Dropi...")
from suppliers.dropi_scraper import DropiWebScraper
scraper = DropiWebScraper()
dropi_count = 0
if not scraper._available:
    print("      Dropi nao configurado. Execute: python main.py dropi-setup")
else:
    dropi_prods = scraper.get_products(max_products=30)
    home_prods = [p for p in dropi_prods if p.category != "Roupas"]
    candidates += home_prods
    dropi_count = len(home_prods)
    print(f"      Dropi: {len(dropi_prods)} total, {dropi_count} sem roupas")
print()

if not candidates:
    print("[AVISO] Nenhum candidato encontrado.")
    print("        Verifique as credenciais CJ e/ou execute dropi-setup")
    sys.exit(1)

print(f"[3/4] Total de candidatos: {len(candidates)}")
print()

# Mostra amostra dos candidatos
print("      Amostra (primeiros 10):")
print("      " + "-" * 60)
for p in candidates[:10]:
    src = "CJ" if p.supplier == "cj_dropshipping" else "Dropi"
    r = pricing.calculate(p.cost_price_usd, p.shipping_cost_usd)
    print(f"      [{src}] R${r.cost_brl:.0f}->R${r.selling_price:.0f} | {p.title[:45]}")
print()

# --- Agente de selecao ---
print("[4/4] Rodando agente de selecao (top 5)...")
agent = ProductSelectorAgent(pricing)
selected = agent.run(candidates, max_products=5)

print(f"\n{'=' * 65}")
print(f"  TOP {len(selected)} SELECIONADOS (NENHUM SERA PUBLICADO)")
print(f"{'=' * 65}\n")

for rank, sp in enumerate(selected, 1):
    src = "CJ" if sp.product.supplier == "cj_dropshipping" else "Dropi"
    print(f"#{rank} [{src}] {sp.product.title[:55]}")
    print(f"    Score   : {sp.score:.1f}")
    print(f"    Custo   : R$ {sp.cost_brl:.2f}")
    print(f"    Venda   : R$ {sp.selling_price:.2f}")
    print(f"    Margem  : {sp.margin * 100:.1f}%")
    print(f"    Categoria: {sp.product.category}")
    print(f"    Detalhes: {' | '.join(sp.reasons[:3])}")
    print()

exchange = pricing._exchange_rate if hasattr(pricing, '_exchange_rate') else 5.70
print(f"Cambio usado: USD 1 = R$ {exchange:.2f}")
print(f"Candidatos avaliados: {len(candidates)}")
print(f"Aprovados: {len(selected)}")
print("\n[OK] Dry-run concluido. NENHUM produto foi publicado.")
