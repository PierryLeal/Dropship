"""
TikTok Shop Open Platform API client.
Docs: https://partner.tiktokshop.com/docv2/page/649a5c96e5ff03002746ca7f

Credenciais necessarias:
  - Cadastre em: https://partner.tiktokshop.com/
  - Crie um app em Seller Center > Minha Conta > API
  - Obtenha: APP_KEY, APP_SECRET, ACCESS_TOKEN
  - Scopes necessarios: product.read, product.write, order.read, order.write

Taxa da plataforma: ~2% (varia por categoria)
Comissao para criadores: 5-20% (opcional, para afiliados TikTok)
"""

import hashlib
import hmac
import json
import logging
import time
from typing import Optional

import requests
from tenacity import retry, stop_after_attempt, wait_exponential

from suppliers.base import SupplierProduct

logger = logging.getLogger(__name__)

TIKTOK_API_BASE = "https://open-api.tiktokglobalshop.com"


class TikTokShopClient:
    _shared_demo_orders: list[dict] = []

    def __init__(self, app_key: str, app_secret: str, access_token: str, shop_id: str = ""):
        self.app_key = app_key
        self.app_secret = app_secret
        self.access_token = access_token
        self.shop_id = shop_id
        self._demo_mode = not (app_key and app_secret and access_token)
        if self._demo_mode:
            logger.warning("TikTok Shop em MODO DEMO - configure TIKTOK_APP_KEY/SECRET/ACCESS_TOKEN no .env")

    # ------------------------------------------------------------------
    # Assinatura HMAC-SHA256 (requerida pelo TikTok)
    # ------------------------------------------------------------------
    def _sign(self, path: str, params: dict, body: str = "") -> str:
        timestamp = params.get("timestamp", "")
        sorted_params = "".join(f"{k}{v}" for k, v in sorted(params.items()) if k != "sign")
        base_str = f"{self.app_secret}{path}{sorted_params}{body}{self.app_secret}"
        return hmac.new(
            self.app_secret.encode("utf-8"),
            base_str.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def _base_params(self) -> dict:
        ts = str(int(time.time()))
        return {
            "app_key": self.app_key,
            "timestamp": ts,
            "access_token": self.access_token,
            "shop_id": self.shop_id,
            "version": "202309",
        }

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def _get(self, path: str, extra_params: dict = None) -> dict:
        params = self._base_params()
        if extra_params:
            params.update(extra_params)
        params["sign"] = self._sign(path, params)
        resp = requests.get(f"{TIKTOK_API_BASE}{path}", params=params, timeout=15)
        resp.raise_for_status()
        return resp.json()

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def _post(self, path: str, payload: dict) -> dict:
        params = self._base_params()
        body = json.dumps(payload)
        params["sign"] = self._sign(path, params, body)
        resp = requests.post(
            f"{TIKTOK_API_BASE}{path}",
            params=params,
            data=body,
            headers={"Content-Type": "application/json"},
            timeout=15,
        )
        resp.raise_for_status()
        return resp.json()

    # ------------------------------------------------------------------
    # Produtos
    # ------------------------------------------------------------------
    def create_product(self, supplier_product: SupplierProduct, selling_price: float) -> Optional[str]:
        """Publica produto no TikTok Shop. Retorna o product_id."""
        if self._demo_mode:
            import uuid
            pid = f"TTSHOP-{uuid.uuid4().hex[:10].upper()}"
            logger.info(f"[DEMO TikTok] Produto criado: {pid} - {supplier_product.title[:50]}")
            return pid

        # TikTok Shop exige imagens hospedadas — faz upload primeiro
        image_ids = []
        for img_url in supplier_product.images[:9]:
            img_id = self._upload_image(img_url)
            if img_id:
                image_ids.append({"uri": img_id})

        payload = {
            "title": supplier_product.title[:255],
            "description": f"<p>{supplier_product.description[:5000]}</p>",
            "category_id": self._get_category_id(supplier_product.category),
            "brand_id": "0",
            "images": image_ids,
            "skus": [
                {
                    "price": {
                        "currency": "BRL",
                        "sale_price": f"{selling_price:.2f}",
                        "original_price": f"{selling_price * 1.1:.2f}",
                    },
                    "stock_infos": [{"warehouse_id": self._get_warehouse_id(), "available_stock": 999}],
                    "identifier_code": {"identifier_type": 5, "identifier_code": f"ALI-{supplier_product.supplier_id}"},
                }
            ],
            "package_weight": {"unit": "KILOGRAM", "value": "0.3"},
            "package_dimensions": {"length": "15", "width": "10", "height": "5", "unit": "CENTIMETER"},
        }

        try:
            data = self._post("/api/products", payload)
            if data.get("code") == 0:
                product_id = data["data"]["product_id"]
                logger.info(f"TikTok Shop: produto publicado {product_id}")
                return str(product_id)
            logger.error(f"TikTok Shop erro ao criar produto: {data.get('message')}")
            return None
        except Exception as e:
            logger.error(f"TikTok Shop create_product error: {e}")
            return None

    def update_product_price(self, platform_id: str, new_price: float) -> bool:
        if self._demo_mode:
            logger.info(f"[DEMO TikTok] Preco atualizado: {platform_id} -> R${new_price:.2f}")
            return True
        try:
            # Busca SKU ID primeiro
            data = self._get(f"/api/products/{platform_id}")
            skus = data.get("data", {}).get("skus", [])
            if not skus:
                return False
            sku_id = skus[0]["id"]
            self._post(f"/api/products/{platform_id}/prices/update", {
                "skus": [{"id": sku_id, "price": {"currency": "BRL", "sale_price": f"{new_price:.2f}"}}]
            })
            return True
        except Exception as e:
            logger.error(f"TikTok update_price error: {e}")
            return False

    def deactivate_product(self, platform_id: str) -> bool:
        if self._demo_mode:
            logger.info(f"[DEMO TikTok] Produto desativado: {platform_id}")
            return True
        try:
            self._post(f"/api/products/inactivated_products", {"product_ids": [platform_id]})
            return True
        except Exception as e:
            logger.error(f"TikTok deactivate error: {e}")
            return False

    # ------------------------------------------------------------------
    # Pedidos
    # ------------------------------------------------------------------
    def get_unfulfilled_orders(self) -> list[dict]:
        """Retorna pedidos pagos aguardando envio."""
        if self._demo_mode:
            return self._shared_demo_orders

        try:
            data = self._get("/api/orders/search", {
                "order_status": 111,    # AWAITING_SHIPMENT
                "page_size": 50,
            })
            orders = data.get("data", {}).get("orders", [])
            return [self._normalize_order(o) for o in orders]
        except Exception as e:
            logger.error(f"TikTok get_orders error: {e}")
            return []

    def _normalize_order(self, raw: dict) -> dict:
        """Converte formato TikTok para formato interno padronizado."""
        return {
            "id": raw.get("order_id", ""),
            "email": raw.get("recipient_address", {}).get("email", ""),
            "financial_status": "paid",
            "total_price": str(raw.get("payment", {}).get("sub_total", {}).get("amount", 0)),
            "line_items": [
                {
                    "product_id": item.get("product_id", ""),
                    "title": item.get("product_name", ""),
                    "quantity": item.get("quantity", 1),
                    "price": str(item.get("sale_price", {}).get("amount", 0)),
                    "sku": item.get("seller_sku", ""),
                }
                for item in raw.get("line_items", [])
            ],
            "shipping_address": {
                "first_name": raw.get("recipient_address", {}).get("name", ""),
                "address1": raw.get("recipient_address", {}).get("full_address", ""),
                "city": raw.get("recipient_address", {}).get("city", ""),
                "province": raw.get("recipient_address", {}).get("state", ""),
                "country": "BR",
                "zip": raw.get("recipient_address", {}).get("zipcode", ""),
                "phone": raw.get("recipient_address", {}).get("phone_number", ""),
            },
            "customer": {
                "first_name": raw.get("recipient_address", {}).get("name", ""),
                "email": raw.get("recipient_address", {}).get("email", ""),
            },
        }

    def mark_fulfilled(self, order_id: str, tracking_number: str, tracking_company: str = "China Post") -> bool:
        if self._demo_mode:
            logger.info(f"[DEMO TikTok] Pedido {order_id} enviado: {tracking_number}")
            return True
        try:
            # TikTok Ship Order
            self._post("/api/fulfillment/orders/ship", {
                "order_id": order_id,
                "tracking_info": {
                    "tracking_number": tracking_number,
                    "shipping_provider_id": self._get_shipping_provider_id(tracking_company),
                },
                "handover_method": 2,  # PICKUP
            })
            return True
        except Exception as e:
            logger.error(f"TikTok mark_fulfilled error: {e}")
            return False

    # ------------------------------------------------------------------
    # Helpers internos
    # ------------------------------------------------------------------
    def _upload_image(self, image_url: str) -> Optional[str]:
        """Faz upload de imagem para o TikTok CDN. Retorna URI."""
        try:
            data = self._post("/api/products/upload_imgs", {"url": image_url, "use_case": "MAIN_IMAGE"})
            if data.get("code") == 0:
                return data["data"]["uri"]
        except Exception:
            pass
        return None

    def _get_category_id(self, category_name: str) -> str:
        """Mapeamento simples de categoria para ID do TikTok Shop."""
        mapping = {
            "Electronics": "601374",
            "Eletrônicos": "601374",
            "Acessórios": "601410",
            "Fotografia": "601374",
            "Casa": "601325",
            "Beleza": "601346",
            "Esportes": "601356",
        }
        for key, val in mapping.items():
            if key.lower() in category_name.lower():
                return val
        return "601374"  # Eletrônicos como padrão

    def _get_warehouse_id(self) -> str:
        try:
            data = self._get("/api/logistics/warehouses/list")
            warehouses = data.get("data", {}).get("warehouses", [])
            if warehouses:
                return warehouses[0]["warehouse_id"]
        except Exception:
            pass
        return ""

    def _get_shipping_provider_id(self, company_name: str) -> str:
        mapping = {
            "China Post": "SP_chnpost",
            "DHL": "SP_dhl",
            "Correios": "SP_correios",
        }
        return mapping.get(company_name, "SP_chnpost")

    def add_demo_order(self, product_platform_id: str, product_title: str, price: float) -> dict:
        """Cria pedido de demo para testar o fluxo."""
        import uuid
        order = {
            "id": f"TT-ORDER-{uuid.uuid4().hex[:8].upper()}",
            "email": "cliente@tiktok.com",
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
                "first_name": "Maria",
                "last_name": "Santos",
                "address1": "Av. Paulista, 1000",
                "city": "Sao Paulo",
                "province": "SP",
                "country": "Brazil",
                "zip": "01310-100",
                "phone": "11988887777",
            },
            "customer": {
                "first_name": "Maria",
                "last_name": "Santos",
                "email": "cliente@tiktok.com",
            },
            "_source": "tiktok_shop",
        }
        self._shared_demo_orders.append(order)
        return order
