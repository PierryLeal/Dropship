# -*- coding: utf-8 -*-
"""
Testa o fluxo completo de pedido automático no CJ sem gastar dinheiro real.

O script:
  1. Busca um produto CJ real (primeiro resultado para "phone holder")
  2. Chama _get_shipping_method() para obter o logisticName
  3. Simula place_order() mostrando o payload que seria enviado (sem POST real)

Uso:
  venv/Scripts/python test_order_flow.py
"""
import sys
import logging
sys.stdout.reconfigure(encoding="utf-8")
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

from config import settings
from suppliers.cj_dropshipping import CJDropshippingClient, CJ_API_BASE
import requests
import time

cj = CJDropshippingClient(settings.cj_email, settings.cj_api_key)

if cj._demo_mode:
    print("\n[AVISO] Modo DEMO ativo — configure CJ_EMAIL e CJ_API_KEY no .env para teste real.\n")
    # Mesmo em demo, testa _get_shipping_method stub
    result = cj.place_order(
        ml_order_id="TEST-ML-001",
        supplier_id="CJ-DEMO-SUP001",
        quantity=1,
        customer_name="João Silva",
        customer_phone="11999998888",
        address="Rua das Flores, 123",
        city="São Paulo",
        province="São Paulo",
        zip_code="01310-100",
    )
    print(f"[DEMO] place_order retornou: {result}")
    sys.exit(0)

# ---- Modo real ----
print("[1] Buscando produto CJ real...")
products = cj.search_products(keyword="car phone holder magnetic", max_price_usd=15, page_size=5)
if not products:
    print("Nenhum produto encontrado. Verifique as credenciais CJ.")
    sys.exit(1)

p = products[0]
pid = p.supplier_id.replace("CJ-", "")
print(f"    Produto: {p.title[:60]}")
print(f"    PID: {pid} | Custo: USD {p.cost_price_usd:.2f}")

print("\n[2] Buscando variant ID...")
vid = cj._get_default_vid(pid)
print(f"    VID: {vid or '(nenhum — usará PID)'}")

print("\n[3] Consultando frete CN → BR...")
logistic = cj._get_shipping_method(vid or pid, uses_vid=bool(vid), to_country="BR")
print(f"    Método de envio: {logistic or 'NENHUM DISPONÍVEL'}")

if not logistic:
    print("\n[ERRO] Nenhum método de frete disponível para este produto. Experimente outro produto.")
    sys.exit(1)

print("\n[4] Payload de pedido que seria enviado ao CJ:")
import json
phone = "+5511999998888"
payload = {
    "orderNumber": "TEST-ML-12345",
    "fromCountryCode": "CN",
    "shippingZip": "01310100",
    "shippingCountryCode": "BR",
    "shippingPhone": phone,
    "shippingCustomerName": "João Silva",
    "shippingAddress": "Rua das Flores, 123",
    "shippingCity": "São Paulo",
    "shippingProvince": "SP",
    "logisticName": logistic,
    "remark": "Dropship order from Mercado Livre Brazil",
    "products": [{"vid": vid, "quantity": 1}] if vid else [{"pid": pid, "quantity": 1}],
}
print(json.dumps(payload, indent=2, ensure_ascii=False))
print("\n[OK] Payload válido. Para processar um pedido real, o OrderManager chamaria cj.place_order() automaticamente.")
print("     Nenhum pedido foi criado neste teste.")
