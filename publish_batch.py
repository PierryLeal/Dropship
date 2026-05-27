# -*- coding: utf-8 -*-
# Publica N produtos no ML, pulando os ja existentes no banco.
# Execute: venv/Scripts/python publish_batch.py
import logging
import sys
import requests as http_req

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
sys.stdout.reconfigure(encoding="utf-8")

MAX_TO_PUBLISH = int(sys.argv[1]) if len(sys.argv) > 1 else 4

from config import settings
from suppliers.cj_dropshipping import CJDropshippingClient
from suppliers.dropi_scraper import DropiWebScraper
from agents.product_selector import ProductSelectorAgent
from pricing.engine import PricingEngine
from platforms.mercadolivre import MercadoLivreClient
from database.connection import SessionLocal
from database.models import Product
import json
from datetime import datetime

print(f"\n{'=' * 65}")
print(f"  PUBLISH BATCH — publicando ate {MAX_TO_PUBLISH} produtos no ML")
print(f"{'=' * 65}\n")

pricing = PricingEngine()
pricing.refresh_exchange_rate()

# --- IDs ja publicados (nao duplicar) ---
with SessionLocal() as db:
    existing_ids = {p[0] for p in db.query(Product.supplier_id).all()}
print(f"[0] Produtos ja no banco: {len(existing_ids)}")

# --- Coletar candidatos ---
print("\n[1/4] Coletando candidatos...")
candidates = []

cj = CJDropshippingClient(settings.cj_email, settings.cj_api_key)
if not cj._demo_mode:
    for kw in ["car phone holder magnetic", "pet hair removal glove", "led ring light mini",
               "electric nail drill", "mini fan portable"]:
        found = cj.search_products(keyword=kw, min_price_usd=2.0, max_price_usd=18.0, page_size=8)
        candidates += found
    print(f"    CJ: {sum(1 for c in candidates if c.supplier == 'cj_dropshipping')} candidatos")

scraper = DropiWebScraper()
if scraper._available:
    dropi = scraper.get_products(max_products=30)
    home = [p for p in dropi if p.category != "Roupas"]
    candidates += home
    print(f"    Dropi: {len(home)} candidatos")

print(f"    Total: {len(candidates)}")

# --- Verificar imagens ---
print("\n[2/4] Verificando imagens...")

def check_image(url: str) -> bool:
    if not url or not url.startswith("http"):
        return False
    try:
        r = http_req.head(url, timeout=8, allow_redirects=True)
        return r.status_code < 400
    except Exception:
        return False

valid = []
for p in candidates:
    img = (p.images[0] if p.images else p.image_url)
    if img and check_image(img):
        if not p.images:
            p.images = [p.image_url]
        valid.append(p)

print(f"    {len(valid)} / {len(candidates)} com imagem OK")

# --- Agente seleciona ---
print(f"\n[3/4] Agente selecionando top {MAX_TO_PUBLISH}...")
agent = ProductSelectorAgent(pricing)
selected = agent.run(valid, max_products=MAX_TO_PUBLISH, existing_ids=existing_ids)
print(f"    {len(selected)} selecionados\n")

# --- Publicar ---
print("[4/4] Publicando no Mercado Livre...\n")
ml = MercadoLivreClient(
    settings.ml_client_id, settings.ml_client_secret,
    settings.ml_access_token, settings.ml_refresh_token,
)

published = []
with SessionLocal() as db:
    for sp in selected:
        p = sp.product
        title_opt = MercadoLivreClient._optimize_title(p.title)
        print(f"  Publicando: {title_opt}")
        print(f"  Custo R${sp.cost_brl:.2f} → Venda R${sp.selling_price:.2f} ({sp.margin*100:.0f}% margem)")

        item_id = ml.create_product(p, sp.selling_price)
        if item_id:
            print(f"  [OK] {item_id}\n")
            cost_usd = p.cost_price_usd if p.supplier == "cj_dropshipping" else 0
            db.add(Product(
                supplier_id=p.supplier_id,
                supplier_url=p.supplier_url,
                platform_id=item_id,
                title=title_opt,
                description=p.description,
                category=p.category,
                image_url=p.images[0] if p.images else "",
                images=json.dumps(p.images),
                cost_price_usd=cost_usd,
                cost_price_brl=sp.cost_brl,
                selling_price=sp.selling_price,
                shipping_cost_usd=p.shipping_cost_usd,
                stock_quantity=p.stock_quantity,
                rating=p.rating,
                orders_count=p.orders_count,
                supplier=p.supplier,
                last_synced_at=datetime.utcnow(),
            ))
            published.append(item_id)
        else:
            print(f"  [ERRO] Falha ao publicar\n")
    db.commit()

print(f"{'=' * 65}")
print(f"  {len(published)} produto(s) publicado(s) com sucesso")
for pid in published:
    print(f"  https://www.mercadolivre.com.br/produto/{pid}")
print(f"{'=' * 65}")
