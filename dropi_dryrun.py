# -*- coding: utf-8 -*-
# Dry-run: raspa produtos do Dropi e mostra resultado SEM publicar nada.
# Execute: venv/Scripts/python dropi_dryrun.py
import json
import logging
import sys

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)

from suppliers.dropi_scraper import DropiWebScraper
from agents.product_selector import ProductSelectorAgent

print("\n" + "=" * 60)
print("  DROPI DRY-RUN — somente leitura, nada sera publicado")
print("=" * 60 + "\n")

scraper = DropiWebScraper()
if not scraper._available:
    print("[ERRO] Sessao nao encontrada. Execute: python main.py dropi-setup")
    sys.exit(1)

print("[1/3] Raspando catalogo do Dropi...")
products = scraper.get_products(max_products=20)
print(f"      {len(products)} produtos encontrados\n")

if not products:
    print("[AVISO] Nenhum produto raspado. Verifique dropi_marketplace.png")
    sys.exit(1)

print("[2/3] Produtos raspados:")
print("-" * 60)
for p in products:
    print(f"  ID       : {p.supplier_id}")
    print(f"  Titulo   : {p.title}")
    print(f"  Preco    : R$ {p.cost_price_usd:.2f}")
    print(f"  Categoria: {p.category}")
    print(f"  Imagem   : {p.image_url[:70] if p.image_url else '(sem imagem)'}")
    print(f"  URL      : {p.supplier_url[:70] if p.supplier_url else '(sem url)'}")
    print()

print("-" * 60)
print(f"\n[3/3] Rodando agente de selecao (top 5)...\n")

agent = ProductSelectorAgent()
selected = agent.run(products, max_products=5)

print(f"\n{'=' * 60}")
print(f"  TOP {len(selected)} SELECIONADOS (nenhum sera publicado)")
print(f"{'=' * 60}\n")

for rank, sp in enumerate(selected, 1):
    print(f"#{rank}  {sp.product.title}")
    print(f"    Score  : {sp.score:.1f}")
    print(f"    Custo  : R$ {sp.cost_brl:.2f}")
    print(f"    Venda  : R$ {sp.selling_price:.2f}")
    print(f"    Margem : {sp.margin * 100:.1f}%")
    print(f"    Detalhes: {' | '.join(sp.reasons)}")
    print()

print("[OK] Dry-run concluido. Nenhum produto foi publicado.")
