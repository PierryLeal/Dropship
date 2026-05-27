# -*- coding: utf-8 -*-
# Publica UM produto real no Mercado Livre para testar o pipeline completo.
# Execute: venv/Scripts/python publish_test.py
import logging
import sys
import requests as http_req

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
sys.stdout.reconfigure(encoding="utf-8")

from config import settings
from suppliers.cj_dropshipping import CJDropshippingClient
from agents.product_selector import ProductSelectorAgent
from pricing.engine import PricingEngine
from platforms.mercadolivre import MercadoLivreClient

print("\n" + "=" * 65)
print("  PUBLISH TEST — publicando 1 produto real no Mercado Livre")
print("=" * 65 + "\n")

pricing = PricingEngine()

# --- Coletar candidatos CJ (imagens publicas garantidas) ---
print("[1/4] Buscando produtos CJ com imagens verificadas...")
cj = CJDropshippingClient(settings.cj_email, settings.cj_api_key)
if cj._demo_mode:
    print("[ERRO] CJ em demo mode. Verifique .env")
    sys.exit(1)

candidates = []
for kw in ["car phone holder magnetic", "pet hair removal glove", "led ring light mini",
           "electric nail drill", "mini fan portable"]:
    found = cj.search_products(keyword=kw, min_price_usd=2.0, max_price_usd=18.0, page_size=8)
    candidates += found

# Tambem tenta Dropi se sessao disponivel
from suppliers.dropi_scraper import DropiWebScraper
scraper = DropiWebScraper()
if scraper._available:
    print("[1b] Buscando produtos Dropi...")
    dropi = scraper.get_products(max_products=20)
    candidates += [p for p in dropi if p.category != "Roupas"]
    print(f"     Dropi: {sum(1 for p in dropi if p.category != 'Roupas')} sem roupas")

print(f"     Total candidatos: {len(candidates)}\n")

# --- Verificar quais tem imagem acessivel ---
print("[2/4] Verificando imagens...")

def check_image(url: str) -> bool:
    if not url or not url.startswith("http"):
        return False
    try:
        r = http_req.head(url, timeout=8, allow_redirects=True)
        return r.status_code < 400
    except Exception:
        return False

valid_candidates = []
for p in candidates:
    if p.images and check_image(p.images[0]):
        valid_candidates.append(p)
    elif p.image_url and check_image(p.image_url):
        if not p.images:
            p.images = [p.image_url]
        valid_candidates.append(p)

print(f"     {len(valid_candidates)} / {len(candidates)} com imagem OK\n")

if not valid_candidates:
    print("[ERRO] Nenhum produto com imagem acessivel.")
    sys.exit(1)

# --- Agente seleciona o melhor ---
print("[3/4] Agente selecionando o melhor produto...")
agent = ProductSelectorAgent(pricing)
selected = agent.run(valid_candidates, max_products=1)

if not selected:
    print("[ERRO] Agente nao selecionou nenhum produto.")
    sys.exit(1)

sp = selected[0]
p = sp.product

print(f"\n{'=' * 65}")
print(f"  PRODUTO SELECIONADO PARA PUBLICACAO")
print(f"{'=' * 65}")
print(f"  Titulo   : {p.title}")
print(f"  Fornecedor: {p.supplier}")
print(f"  Score    : {sp.score:.1f}")
print(f"  Custo    : R$ {sp.cost_brl:.2f}")
print(f"  Venda    : R$ {sp.selling_price:.2f}")
print(f"  Margem   : {sp.margin * 100:.1f}%")
print(f"  Categoria: {p.category}")
print(f"  Imagem   : {p.images[0][:80] if p.images else '(sem imagem)'}")
print(f"  URL      : {p.supplier_url}")
print(f"{'=' * 65}\n")

confirm = input("Confirma publicacao no Mercado Livre? [s/N] ").strip().lower()
if confirm != "s":
    print("Cancelado.")
    sys.exit(0)

# --- Publicar no ML ---
print("\n[4/4] Publicando no Mercado Livre...")
ml = MercadoLivreClient(
    settings.ml_client_id, settings.ml_client_secret,
    settings.ml_access_token, settings.ml_refresh_token,
)

item_id = ml.create_product(p, sp.selling_price)

if item_id:
    print(f"\n[OK] Produto publicado com sucesso!")
    print(f"     ID: {item_id}")
    print(f"     URL: https://www.mercadolivre.com.br/p/{item_id}")
    print(f"     Titulo: {p.title[:60]}")
    print(f"     Preco: R$ {sp.selling_price:.2f}")
else:
    print("\n[ERRO] Falha ao publicar. Verifique os logs acima.")
