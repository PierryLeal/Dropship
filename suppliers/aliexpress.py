"""
AliExpress integration via Affiliate API v2.
Docs: https://portals.aliexpress.com/affiPortal/web/product/api.htm

Para testar sem credenciais, use o modo DEMO (retorna dados fictícios).
"""

import hashlib
import hmac
import json
import time
import logging
from typing import Optional
from urllib.parse import urlencode

import requests
from tenacity import retry, stop_after_attempt, wait_exponential

from .base import SupplierProduct

logger = logging.getLogger(__name__)

ALIEXPRESS_API_URL = "https://api-sg.aliexpress.com/sync"


class AliExpressClient:
    def __init__(self, app_key: str, app_secret: str, tracking_id: str = ""):
        self.app_key = app_key
        self.app_secret = app_secret
        self.tracking_id = tracking_id
        self._demo_mode = not (app_key and app_secret)
        if self._demo_mode:
            logger.warning("AliExpress rodando em MODO DEMO — configure ALIEXPRESS_APP_KEY/SECRET no .env")

    # ------------------------------------------------------------------
    # Signing (HMAC-MD5 conforme spec AliExpress OpenAPI)
    # ------------------------------------------------------------------
    def _sign(self, params: dict) -> str:
        sorted_params = "".join(f"{k}{v}" for k, v in sorted(params.items()))
        sign_str = self.app_secret + sorted_params + self.app_secret
        return hmac.new(
            self.app_secret.encode("utf-8"),
            sign_str.encode("utf-8"),
            hashlib.md5,
        ).hexdigest().upper()

    def _build_params(self, method: str, extra: dict) -> dict:
        params = {
            "method": method,
            "app_key": self.app_key,
            "sign_method": "hmac",
            "timestamp": str(int(time.time() * 1000)),
            "format": "json",
            "v": "2.0",
            **extra,
        }
        params["sign"] = self._sign(params)
        return params

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def _call(self, method: str, extra: dict) -> dict:
        params = self._build_params(method, extra)
        resp = requests.post(ALIEXPRESS_API_URL, data=params, timeout=15)
        resp.raise_for_status()
        return resp.json()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def search_products(
        self,
        keywords: str,
        category_id: Optional[str] = None,
        min_price: float = 5.0,
        max_price: float = 50.0,
        min_rating: float = 4.5,
        sort: str = "SALE_PRICE_ASC",
        page: int = 1,
        page_size: int = 20,
    ) -> list[SupplierProduct]:
        if self._demo_mode:
            return self._demo_products(keywords)

        extra = {
            "fields": "productId,productTitle,salePrice,imageUrl,productUrl,shopScore,tradeCount,commission",
            "keywords": keywords,
            "sort": sort,
            "pageNo": page,
            "pageSize": page_size,
            "targetCurrency": "USD",
            "targetLanguage": "PT",
            "trackingId": self.tracking_id,
        }
        if category_id:
            extra["categoryId"] = category_id
        if min_price:
            extra["minPrice"] = min_price
        if max_price:
            extra["maxPrice"] = max_price

        try:
            data = self._call("aliexpress.affiliate.product.query", extra)
            items = (
                data.get("aliexpress_affiliate_product_query_response", {})
                    .get("resp_result", {})
                    .get("result", {})
                    .get("products", {})
                    .get("product", [])
            )
            products = []
            for item in items:
                sale = item.get("sale_price", {})
                price = float(sale.get("amount", 0)) if isinstance(sale, dict) else float(sale)
                if price < min_price or price > max_price:
                    continue
                rating = float(item.get("evaluate_rate", "0").replace("%", "")) / 20  # convert to 0-5
                if rating < min_rating:
                    continue
                products.append(SupplierProduct(
                    supplier_id=str(item["product_id"]),
                    supplier_url=item.get("product_detail_url", ""),
                    title=item.get("product_title", ""),
                    description=item.get("product_title", ""),
                    cost_price_usd=price,
                    shipping_cost_usd=0.0,
                    image_url=item.get("product_main_image_url", ""),
                    images=[item.get("product_main_image_url", "")],
                    category=item.get("second_level_category_name", ""),
                    stock_quantity=999,
                    rating=rating,
                    orders_count=int(item.get("trade_count", 0)),
                ))
            return products
        except Exception as e:
            logger.error(f"Erro ao buscar produtos AliExpress: {e}")
            return []

    def get_product_detail(self, product_id: str) -> Optional[SupplierProduct]:
        if self._demo_mode:
            return self._demo_products("demo")[0]

        extra = {
            "product_ids": product_id,
            "fields": "productId,productTitle,productDescription,salePrice,imageUrls,productUrl,shopScore,tradeCount",
            "targetCurrency": "USD",
            "targetLanguage": "PT",
            "trackingId": self.tracking_id,
        }
        try:
            data = self._call("aliexpress.affiliate.productdetail.get", extra)
            items = (
                data.get("aliexpress_affiliate_productdetail_get_response", {})
                    .get("resp_result", {})
                    .get("result", {})
                    .get("products", {})
                    .get("product", [])
            )
            if not items:
                return None
            item = items[0]
            sale = item.get("sale_price", {})
            price = float(sale.get("amount", 0)) if isinstance(sale, dict) else float(sale)
            raw_images = item.get("product_video_url", "")
            images_str = item.get("imageUrls", "") or item.get("image_u_r_ls", "")
            images = [img.strip() for img in images_str.split(";") if img.strip()] if images_str else []
            return SupplierProduct(
                supplier_id=str(item["product_id"]),
                supplier_url=item.get("product_detail_url", ""),
                title=item.get("product_title", ""),
                description=item.get("product_description", item.get("product_title", "")),
                cost_price_usd=price,
                shipping_cost_usd=0.0,
                image_url=images[0] if images else "",
                images=images,
                category=item.get("second_level_category_name", ""),
                stock_quantity=999,
                rating=float(item.get("evaluate_rate", "0").replace("%", "")) / 20,
                orders_count=int(item.get("trade_count", 0)),
            )
        except Exception as e:
            logger.error(f"Erro ao buscar detalhe do produto {product_id}: {e}")
            return None

    # ------------------------------------------------------------------
    # Demo mode (dados fictícios para desenvolvimento)
    # ------------------------------------------------------------------
    def _demo_products(self, keywords: str) -> list[SupplierProduct]:
        demo_catalog = [
            SupplierProduct(
                supplier_id="DEMO-001",
                supplier_url="https://aliexpress.com/item/demo-001.html",
                title="Fone Bluetooth TWS sem fio com cancelamento de ruído",
                description="Fone de ouvido sem fio com cancelamento ativo de ruído, bateria de 30h, resistente à água IPX5.",
                cost_price_usd=8.50,
                shipping_cost_usd=1.20,
                image_url="https://picsum.photos/seed/fone/400/400",
                images=["https://picsum.photos/seed/fone/400/400", "https://picsum.photos/seed/fone2/400/400"],
                category="Eletrônicos",
                stock_quantity=500,
                rating=4.8,
                orders_count=12500,
            ),
            SupplierProduct(
                supplier_id="DEMO-002",
                supplier_url="https://aliexpress.com/item/demo-002.html",
                title="Smartwatch Esportivo IP68 Monitor Cardíaco GPS",
                description="Smartwatch completo com GPS, monitor cardíaco, SpO2, 7 dias de bateria e mais de 100 modos esportivos.",
                cost_price_usd=15.00,
                shipping_cost_usd=2.00,
                image_url="https://picsum.photos/seed/watch/400/400",
                images=["https://picsum.photos/seed/watch/400/400"],
                category="Eletrônicos",
                stock_quantity=300,
                rating=4.7,
                orders_count=8900,
            ),
            SupplierProduct(
                supplier_id="DEMO-003",
                supplier_url="https://aliexpress.com/item/demo-003.html",
                title="Organizador de Cabos Magnético Silicone 3-em-1",
                description="Organize seus cabos USB-C, Lightning e micro-USB com facilidade. Silicone premium, ímã embutido.",
                cost_price_usd=2.50,
                shipping_cost_usd=0.80,
                image_url="https://picsum.photos/seed/cabo/400/400",
                images=["https://picsum.photos/seed/cabo/400/400"],
                category="Acessórios",
                stock_quantity=1000,
                rating=4.9,
                orders_count=32000,
            ),
            SupplierProduct(
                supplier_id="DEMO-004",
                supplier_url="https://aliexpress.com/item/demo-004.html",
                title="Carregador Rápido 65W GaN USB-C + USB-A",
                description="Carregador GaN ultra-compacto 65W com 2 portas USB-C e 1 USB-A. Carrega notebook, tablet e celular simultaneamente.",
                cost_price_usd=12.00,
                shipping_cost_usd=1.50,
                image_url="https://picsum.photos/seed/charger/400/400",
                images=["https://picsum.photos/seed/charger/400/400"],
                category="Eletrônicos",
                stock_quantity=200,
                rating=4.8,
                orders_count=15600,
            ),
            SupplierProduct(
                supplier_id="DEMO-005",
                supplier_url="https://aliexpress.com/item/demo-005.html",
                title="Luz LED Ring Light para Selfie e Lives 26cm",
                description="Ring light profissional 26cm com 3 tons de luz, suporte de celular articulado, cabo USB e 10 níveis de brilho.",
                cost_price_usd=9.00,
                shipping_cost_usd=3.00,
                image_url="https://picsum.photos/seed/ring/400/400",
                images=["https://picsum.photos/seed/ring/400/400"],
                category="Fotografia",
                stock_quantity=150,
                rating=4.6,
                orders_count=7200,
            ),
        ]
        return demo_catalog
