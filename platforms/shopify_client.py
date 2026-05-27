"""
Shopify REST Admin API client.
Docs: https://shopify.dev/docs/api/admin-rest

Requer: Private App com scopes:
  read_products, write_products, read_orders, write_orders,
  read_fulfillments, write_fulfillments
"""

import json
import logging
from typing import Optional

import requests
from tenacity import retry, stop_after_attempt, wait_exponential

from suppliers.base import SupplierProduct

logger = logging.getLogger(__name__)


class ShopifyClient:
    # Shared across instances in demo mode
    _shared_demo_orders: list[dict] = []
    _shared_demo_products: list[dict] = []

    def __init__(self, shop_url: str, access_token: str):
        self.shop_url = shop_url.rstrip("/")
        self.access_token = access_token
        self._demo_mode = not (shop_url and access_token)
        if self._demo_mode:
            logger.warning("Shopify rodando em MODO DEMO — configure SHOPIFY_SHOP_URL/ACCESS_TOKEN no .env")

    @property
    def _base_url(self) -> str:
        return f"https://{self.shop_url}/admin/api/2024-01"

    @property
    def _headers(self) -> dict:
        return {
            "X-Shopify-Access-Token": self.access_token,
            "Content-Type": "application/json",
        }

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def _get(self, path: str, params: dict = None) -> dict:
        resp = requests.get(f"{self._base_url}{path}", headers=self._headers, params=params, timeout=15)
        resp.raise_for_status()
        return resp.json()

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def _post(self, path: str, payload: dict) -> dict:
        resp = requests.post(f"{self._base_url}{path}", headers=self._headers, json=payload, timeout=15)
        resp.raise_for_status()
        return resp.json()

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def _put(self, path: str, payload: dict) -> dict:
        resp = requests.put(f"{self._base_url}{path}", headers=self._headers, json=payload, timeout=15)
        resp.raise_for_status()
        return resp.json()

    # ------------------------------------------------------------------
    # Products
    # ------------------------------------------------------------------
    def create_product(self, supplier_product: SupplierProduct, selling_price: float) -> Optional[str]:
        """Publica produto na loja Shopify. Retorna o ID do produto criado."""
        if self._demo_mode:
            import uuid
            pid = f"DEMO-SHOP-{uuid.uuid4().hex[:8].upper()}"
            self._shared_demo_products.append({"id": pid, "title": supplier_product.title})
            logger.info(f"[DEMO] Produto criado: {pid} - {supplier_product.title}")
            return pid

        images = [{"src": url} for url in supplier_product.images[:10] if url]
        payload = {
            "product": {
                "title": supplier_product.title,
                "body_html": f"<p>{supplier_product.description}</p>",
                "vendor": "Dropship Store",
                "product_type": supplier_product.category,
                "status": "active",
                "images": images,
                "variants": [
                    {
                        "price": f"{selling_price:.2f}",
                        "sku": f"ALI-{supplier_product.supplier_id}",
                        "inventory_management": None,
                        "fulfillment_service": "manual",
                        "requires_shipping": True,
                    }
                ],
            }
        }
        try:
            data = self._post("/products.json", payload)
            product_id = str(data["product"]["id"])
            logger.info(f"Produto publicado no Shopify: {product_id}")
            return product_id
        except Exception as e:
            logger.error(f"Erro ao criar produto no Shopify: {e}")
            return None

    def update_product_price(self, platform_id: str, new_price: float) -> bool:
        if self._demo_mode:
            logger.info(f"[DEMO] Preço atualizado: {platform_id} → R${new_price:.2f}")
            return True
        try:
            data = self._get(f"/products/{platform_id}.json")
            variants = data.get("product", {}).get("variants", [])
            if not variants:
                return False
            variant_id = variants[0]["id"]
            self._put(f"/variants/{variant_id}.json", {"variant": {"id": variant_id, "price": f"{new_price:.2f}"}})
            return True
        except Exception as e:
            logger.error(f"Erro ao atualizar preço {platform_id}: {e}")
            return False

    def archive_product(self, platform_id: str) -> bool:
        if self._demo_mode:
            logger.info(f"[DEMO] Produto arquivado: {platform_id}")
            return True
        try:
            self._put(f"/products/{platform_id}.json", {"product": {"id": platform_id, "status": "archived"}})
            return True
        except Exception as e:
            logger.error(f"Erro ao arquivar produto {platform_id}: {e}")
            return False

    # ------------------------------------------------------------------
    # Orders
    # ------------------------------------------------------------------
    def get_unfulfilled_orders(self) -> list[dict]:
        """Retorna pedidos não cumpridos (aguardando envio)."""
        if self._demo_mode:
            return self._shared_demo_orders

        try:
            data = self._get("/orders.json", params={
                "fulfillment_status": "unfulfilled",
                "financial_status": "paid",
                "status": "open",
                "limit": 50,
            })
            return data.get("orders", [])
        except Exception as e:
            logger.error(f"Erro ao buscar pedidos Shopify: {e}")
            return []

    def mark_fulfilled(self, order_id: str, tracking_number: str, tracking_company: str = "China Post") -> bool:
        """Marca pedido como enviado com código de rastreio."""
        if self._demo_mode:
            logger.info(f"[DEMO] Pedido {order_id} marcado como enviado: {tracking_number}")
            return True
        try:
            # Obter fulfillment order
            fo_data = self._get(f"/orders/{order_id}/fulfillment_orders.json")
            fo_id = fo_data["fulfillment_orders"][0]["id"]

            payload = {
                "fulfillment": {
                    "message": "Pedido enviado pelo fornecedor.",
                    "notify_customer": True,
                    "tracking_info": {
                        "number": tracking_number,
                        "company": tracking_company,
                    },
                    "line_items_by_fulfillment_order": [{"fulfillment_order_id": fo_id}],
                }
            }
            self._post("/fulfillments.json", payload)
            return True
        except Exception as e:
            logger.error(f"Erro ao marcar pedido {order_id} como enviado: {e}")
            return False

    def add_demo_order(self, product_platform_id: str, product_title: str, price: float) -> dict:
        """Cria pedido de demo para testar o fluxo completo."""
        import uuid
        order = {
            "id": f"DEMO-ORDER-{uuid.uuid4().hex[:8].upper()}",
            "email": "cliente@exemplo.com",
            "financial_status": "paid",
            "fulfillment_status": None,
            "total_price": str(price),
            "line_items": [{
                "id": f"LI-{uuid.uuid4().hex[:6].upper()}",
                "product_id": product_platform_id,
                "title": product_title,
                "quantity": 1,
                "price": str(price),
                "sku": f"ALI-{product_platform_id}",
            }],
            "shipping_address": {
                "first_name": "João",
                "last_name": "Silva",
                "address1": "Rua das Flores, 123",
                "city": "São Paulo",
                "province": "SP",
                "country": "Brazil",
                "zip": "01310-100",
                "phone": "11999999999",
            },
            "customer": {
                "first_name": "João",
                "last_name": "Silva",
                "email": "cliente@exemplo.com",
            },
        }
        self._shared_demo_orders.append(order)
        return order
