# -*- coding: utf-8 -*-
"""Encontra produto barato e leve ideal para R$50 de capital inicial."""
import sys, logging
sys.stdout.reconfigure(encoding="utf-8")
logging.basicConfig(level=logging.WARNING)

from config import settings
from suppliers.cj_dropshipping import CJDropshippingClient, CJ_API_BASE
import requests, time

cj = CJDropshippingClient(settings.cj_email, settings.cj_api_key)

if cj._demo_mode:
    print("Configure CJ_EMAIL e CJ_API_KEY no .env")
    sys.exit(1)

# Produtos muito leves (< 100g) que vendem rápido — frete menor
KEYWORDS = [
    "phone grip popsocket",
    "cable clip organizer",
    "silicone earbud case",
    "screen cleaning spray",
    "mini carabiner clip",
    "sticky phone wallet card",
    "phone stand ring holder",
    "microfiber cleaning cloth",
    "cable winder organizer",
    "dust plug phone",
]

USD_TO_BRL = 5.80  # taxa conservadora

results = []
for kw in KEYWORDS:
    prods = cj.search_products(keyword=kw, min_price_usd=0.5, max_price_usd=6.0, page_size=8)
    for p in prods:
        if p.cost_price_usd <= 5.0:
            results.append((kw, p))

if not results:
    print("Nenhum produto encontrado.")
    sys.exit(1)

# Ordena por custo
results.sort(key=lambda x: x[1].cost_price_usd)

# Checa frete real dos 5 mais baratos
print(f"\n{'='*65}")
print(f"{'PRODUTO':<40} {'USD':>5} {'FRETE':>6} {'TOTAL BRL':>9}")
print(f"{'='*65}")

checked = 0
for kw, p in results[:15]:
    pid = p.supplier_id.replace("CJ-", "")
    vid = cj._get_default_vid(pid)
    time.sleep(1.2)

    try:
        products_payload = [{"vid": vid, "quantity": 1}] if vid else [{"pid": pid, "quantity": 1}]
        resp = requests.post(
            f"{CJ_API_BASE}/logistic/freightCalculate",
            headers=cj._headers,
            json={"startCountryCode": "CN", "endCountryCode": "BR", "products": products_payload},
            timeout=20,
        )
        data = resp.json()
        opts = data.get("data") or []
        if not opts:
            continue

        # Pega o mais barato
        cheapest = min(opts, key=lambda o: float(o.get("freight") or 99))
        freight_usd = float(cheapest.get("freight") or 0)
        logistic = cheapest.get("logisticName", "?")
        total_usd = p.cost_price_usd + freight_usd
        total_brl = total_usd * USD_TO_BRL
        orders_with_50 = int(50 / total_brl)

        title = p.title[:38]
        print(f"{title:<40} {p.cost_price_usd:>4.2f}  {freight_usd:>5.2f}  R${total_brl:>7.2f}  [{orders_with_50}x com R$50] via {logistic[:25]}")

        checked += 1
        if checked >= 5:
            break
    except Exception as e:
        continue

print(f"\n[*] Taxa câmbio usada: USD 1 = R${USD_TO_BRL}")
print("[*] [Nx com R$50] = quantos pedidos você consegue cobrir com R$50 de saldo")
