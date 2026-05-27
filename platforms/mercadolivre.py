"""
Mercado Livre API client (Mercado Livre Brasil).
Docs: https://developers.mercadolibre.com.br/

Por que ML para comecar sem verba:
- Trafego organico de milhoes de usuarios (gratis)
- Funciona com CPF (nao precisa de CNPJ)
- Paga em 14 dias apos a entrega (seguro)
- Comissao: ~12-16% (clasico) ou 18% (premium, mais visibilidade)
- Frota propria (Mercado Envios) - cliente confia

Scopes OAuth necessarios:
  read, write, offline_access

Passo a passo para obter credenciais:
  1. Acesse: developers.mercadolibre.com.br
  2. Crie uma aplicacao
  3. Configure a URL de redirect para http://localhost:8000/auth/ml/callback
  4. Copie CLIENT_ID e CLIENT_SECRET para o .env
  5. Acesse http://localhost:8000/auth/ml para autorizar
"""

import json
import logging
from datetime import datetime, timedelta
from typing import Optional

import requests
from tenacity import retry, stop_after_attempt, wait_exponential

from suppliers.base import SupplierProduct

logger = logging.getLogger(__name__)

ML_API_BASE = "https://api.mercadolibre.com"
ML_AUTH_URL = "https://auth.mercadolivre.com.br/authorization"
ML_TOKEN_URL = "https://api.mercadolibre.com/oauth/token"

# Categorias ML mais usadas para dropshipping
CATEGORY_MAP = {
    "Eletrônicos": "MLB1051",       # Eletrônicos, Áudio e Vídeo
    "Acessórios": "MLB1648",        # Acessórios para Celulares
    "Casa": "MLB1574",              # Casa, Móveis e Decoração
    "Esportes": "MLB1276",          # Esportes e Fitness
    "Beleza": "MLB1246",            # Beleza e Cuidado Pessoal
    "Pet": "MLB1814",               # Animais e Mascotas
    "Roupas": "MLB1430",            # Roupas e Acessórios
    "Geral": "MLB1574",             # Casa como fallback genérico
    "default": "MLB1574",
}


class MercadoLivreClient:
    _shared_demo_orders: list[dict] = []

    def __init__(self, client_id: str, client_secret: str, access_token: str = "", refresh_token: str = ""):
        self.client_id = client_id
        self.client_secret = client_secret
        self.access_token = access_token
        self.refresh_token = refresh_token
        self._demo_mode = not (client_id and client_secret and access_token)
        self._seller_id: Optional[str] = None
        if self._demo_mode:
            logger.warning("Mercado Livre em MODO DEMO - configure ML_CLIENT_ID/SECRET/ACCESS_TOKEN no .env")

    @property
    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.access_token}"}

    # ------------------------------------------------------------------
    # OAuth2
    # ------------------------------------------------------------------
    def get_auth_url(self, redirect_uri: str) -> str:
        return (
            f"{ML_AUTH_URL}?response_type=code"
            f"&client_id={self.client_id}"
            f"&redirect_uri={redirect_uri}"
        )

    def exchange_code(self, code: str, redirect_uri: str) -> dict:
        """Troca o code OAuth2 por access_token + refresh_token."""
        resp = requests.post(ML_TOKEN_URL, data={
            "grant_type": "authorization_code",
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "code": code,
            "redirect_uri": redirect_uri,
        })
        resp.raise_for_status()
        data = resp.json()
        self.access_token = data["access_token"]
        self.refresh_token = data.get("refresh_token", "")
        return data

    def refresh_access_token(self) -> bool:
        """Renova o access_token usando o refresh_token (expira em 6h)."""
        if not self.refresh_token:
            return False
        try:
            resp = requests.post(ML_TOKEN_URL, data={
                "grant_type": "refresh_token",
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "refresh_token": self.refresh_token,
            })
            resp.raise_for_status()
            data = resp.json()
            self.access_token = data["access_token"]
            self.refresh_token = data.get("refresh_token", self.refresh_token)
            logger.info("ML access_token renovado")
            return True
        except Exception as e:
            logger.error(f"Erro ao renovar ML token: {e}")
            return False

    # ------------------------------------------------------------------
    # HTTP helpers
    # ------------------------------------------------------------------
    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def _get(self, path: str, params: dict = None) -> dict:
        resp = requests.get(f"{ML_API_BASE}{path}", headers=self._headers, params=params, timeout=15)
        if resp.status_code == 401:
            self.refresh_access_token()
            resp = requests.get(f"{ML_API_BASE}{path}", headers=self._headers, params=params, timeout=15)
        resp.raise_for_status()
        return resp.json()

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def _post(self, path: str, payload: dict) -> dict:
        resp = requests.post(f"{ML_API_BASE}{path}", headers=self._headers, json=payload, timeout=15)
        if resp.status_code == 401:
            self.refresh_access_token()
            resp = requests.post(f"{ML_API_BASE}{path}", headers=self._headers, json=payload, timeout=15)
        resp.raise_for_status()
        return resp.json()

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def _put(self, path: str, payload: dict) -> dict:
        resp = requests.put(f"{ML_API_BASE}{path}", headers=self._headers, json=payload, timeout=15)
        resp.raise_for_status()
        return resp.json()

    def get_seller_id(self) -> str:
        if self._seller_id:
            return self._seller_id
        try:
            data = self._get("/users/me")
            self._seller_id = str(data["id"])
        except Exception:
            self._seller_id = "DEMO"
        return self._seller_id

    # ------------------------------------------------------------------
    # Produtos
    # ------------------------------------------------------------------
    @staticmethod
    def _optimize_title(raw_title: str) -> str:
        """
        Traduz termos em ingles comuns e formata o titulo para ML Brasil.
        Limite: 60 caracteres. ML penaliza titulos muito genéricos ou em inglês.
        """
        t = raw_title.strip()
        replacements = [
            # --- Frases compostas mais longas PRIMEIRO (ordem crítica) ---
            ("Facial Hair Removal Cream Kit", "Kit Creme Depilatório Facial"),
            ("Facial Hair Removal Cream", "Creme Depilatório Facial"),
            ("Pet Hair Removal Gloves", "Luva Anti-Pelos para Pet"),
            ("Pet Hair Removal Glove", "Luva Anti-Pelos para Pet"),
            ("Pet Grooming Brush", "Escova de Grooming Pet"),
            ("Pet Grooming", "Escovação Pet"),
            ("Pet Nail Grinder", "Lixa de Unhas Elétrica para Pet"),
            ("Hair Removal Glove", "Luva Remove Pelos"),
            ("Hair Removal", "Remoção de Pelos"),
            ("Spin Mop", "Mop Giratório 360"),
            ("Flat Mop", "Mop Flat Microfibra"),
            ("Car Phone Holder Magnetic", "Suporte Veicular Magnético"),
            ("Car Phone Holder", "Suporte Veicular para Celular"),
            ("Magnetic Phone Holder", "Suporte Celular Magnético"),
            ("Phone Holder", "Suporte para Celular"),
            ("Drawer Organizer", "Organizador de Gaveta"),
            ("Kitchen Organizer", "Organizador de Cozinha"),
            ("Bathroom Shelf", "Prateleira para Banheiro"),
            ("Cable Organizer", "Organizador de Cabos"),
            ("LED Ring Light", "Ring Light LED"),
            ("Ring Light", "Ring Light"),
            ("Electric Nail Drill", "Manicure Elétrica"),
            ("Nail Grinder", "Lixa de Unhas Elétrica"),
            ("Nail Care Pen", "Caneta para Cuidado de Unhas"),
            ("Portable Fan", "Ventilador Portátil"),
            ("Mini Fan", "Mini Ventilador"),
            ("Sonic Electric Toothbrush", "Escova de Dentes Sônica Elétrica"),
            ("Electric Toothbrush", "Escova de Dentes Elétrica"),
            ("Toothbrush", "Escova de Dentes"),
            ("Mint Toothpaste", "Creme Dental Menta"),
            ("Toothpaste", "Creme Dental"),
            ("Vegetable Slicer Cutter", "Cortador Fatiador de Legumes"),
            ("Vegetable Slicer", "Cortador de Legumes"),
            ("Face Massage Roller", "Rolo Massageador Facial"),
            ("Face Massage", "Massagem Facial"),
            ("Massage Roller", "Rolo Massageador"),
            ("Snowflake Projection Lamp", "Luminária Projetor Floco de Neve"),
            ("Projection Lamp", "Luminária Projetora"),
            ("Water Fountain", "Bebedouro Automático"),
            ("Cat Water Fountain", "Bebedouro para Gatos"),
            ("Stainless Steel", "Inox"),
            ("For Sensitive Skin", "Pele Sensível"),
            ("Gentle Formula", "Fórmula Suave"),
            ("Rechargeable USB", "Recarregável USB"),
            ("Rechargeable", "Recarregável"),
            ("Cordless", "Sem Fio"),
            ("Portable Home Electric", "Elétrico Portátil"),
            ("Portable", "Portátil"),
            ("Electric", "Elétrico"),
            ("Home", ""),
            ("Sonic", "Sônico"),
            ("Upgraded", ""),
            ("Patterns", "Padrões"),
            ("Christmas", "Natal"),
            ("Decoration", "Decoração"),
            ("Gloves", "Luvas"),
            ("Glove", "Luva"),
            ("Snug Elastic Wrist", ""),
            ("Maglev Motor", "Motor de Alta Performance"),
            ("With LED Light", "com Luz LED"),
            ("With", "com"),
            ("For", "para"),
            ("And", "e"),
            ("Kit,", "Kit"),
        ]
        for eng, pt in replacements:
            t = t.replace(eng, pt)
        # Remove multiplos espacos
        import re
        t = re.sub(r"\s+", " ", t).strip()
        # Remove sufixos de tamanho/variante desnecessarios ao final
        t = re.sub(r",\s*(50ml|100ml|\d+ml|\d+g|\d+ pcs?\.?).*$", "", t, flags=re.IGNORECASE)
        return t[:60]

    def create_product(self, supplier_product: SupplierProduct, selling_price: float) -> Optional[str]:
        """
        Publica produto no ML. Retorna o item_id (ex: MLB12345678).

        Modo de listagem:
        - "gold_special" (Classico): 12% comissao, sem anuncio
        - "gold_pro" (Premium): 16-18% comissao, aparece no topo
        Comecamos com "gold_special" para minimizar custos.
        """
        if self._demo_mode:
            import uuid
            pid = f"MLB{uuid.uuid4().int % 999999999:09d}"
            logger.info(f"[DEMO ML] Produto criado: {pid} - {supplier_product.title[:50]}")
            return pid

        category_id = CATEGORY_MAP.get(supplier_product.category, CATEGORY_MAP["default"])

        # Tenta identificar categoria automaticamente via ML
        try:
            cat_data = self._get(f"/sites/MLB/domain_discovery/search", {"q": supplier_product.title, "limit": 1})
            if cat_data:
                category_id = cat_data[0].get("category_id", category_id)
        except Exception:
            pass

        title = self._optimize_title(supplier_product.title)

        # Descricao estruturada
        description_html = (
            f"<h2>{title}</h2>"
            f"<p>{supplier_product.description}</p>"
            f"<ul>"
            f"<li>Produto novo, enviado diretamente ao seu endereço</li>"
            f"<li>Garantia de 90 dias</li>"
            f"<li>Duvidas? Entre em contato pelo chat do Mercado Livre</li>"
            f"</ul>"
        )

        payload = {
            "title": title[:60],
            "category_id": category_id,
            "price": round(selling_price, 2),
            "currency_id": "BRL",
            "available_quantity": 100,
            "buying_mode": "buy_it_now",
            "condition": "new",
            "listing_type_id": "gold_special",
            "sale_terms": [
                {"id": "WARRANTY_TYPE", "value_name": "Garantia do vendedor"},
                {"id": "WARRANTY_TIME", "value_name": "90 dias"},
            ],
            "pictures": [{"source": url} for url in supplier_product.images[:12] if url],
            "description": {"plain_text": supplier_product.description[:50000]},
            "attributes": [
                {"id": "BRAND", "value_name": "Importado"},
                {"id": "MODEL", "value_name": supplier_product.supplier_id},
            ],
            "shipping": {
                "mode": "me2",          # Mercado Envios 2 (frete gerenciado pelo ML)
                "free_shipping": False,
            },
        }

        try:
            data = self._post("/items", payload)
            item_id = data.get("id", "")
            logger.info(f"ML: produto publicado {item_id}")
            return item_id
        except Exception as e:
            # Tenta extrair mensagem de erro detalhada do ML
            err_body = ""
            if hasattr(e, "response") and e.response is not None:
                try:
                    err_body = e.response.json()
                except Exception:
                    err_body = e.response.text[:300]
            logger.error(f"ML create_product error: {e} | response: {err_body}")
            return None

    def update_product_price(self, platform_id: str, new_price: float) -> bool:
        if self._demo_mode:
            logger.info(f"[DEMO ML] Preco atualizado: {platform_id} -> R${new_price:.2f}")
            return True
        try:
            self._put(f"/items/{platform_id}", {"price": round(new_price, 2)})
            return True
        except Exception as e:
            logger.error(f"ML update_price error: {e}")
            return False

    def archive_product(self, platform_id: str) -> bool:
        if self._demo_mode:
            logger.info(f"[DEMO ML] Produto arquivado: {platform_id}")
            return True
        try:
            self._put(f"/items/{platform_id}", {"status": "paused"})
            return True
        except Exception as e:
            logger.error(f"ML archive error: {e}")
            return False

    # ------------------------------------------------------------------
    # Pedidos
    # ------------------------------------------------------------------
    def get_unfulfilled_orders(self) -> list[dict]:
        """Retorna pedidos pagos aguardando envio."""
        if self._demo_mode:
            return self._shared_demo_orders

        seller_id = self.get_seller_id()
        try:
            data = self._get(f"/orders/search", {
                "seller": seller_id,
                "order.status": "paid",
                "sort": "date_desc",
                "limit": 50,
            })
            orders = data.get("results", [])
            return [self._normalize_order(o) for o in orders if not self._is_fulfilled(o)]
        except Exception as e:
            logger.error(f"ML get_orders error: {e}")
            return []

    def _is_fulfilled(self, order: dict) -> bool:
        """Verifica se o pedido ja tem rastreio."""
        shipment_id = order.get("shipping", {}).get("id")
        if not shipment_id:
            return False
        try:
            ship = self._get(f"/shipments/{shipment_id}")
            return ship.get("status") in ("shipped", "delivered", "ready_to_ship")
        except Exception:
            return False

    def _normalize_order(self, raw: dict) -> dict:
        buyer = raw.get("buyer", {})
        shipping_addr = raw.get("shipping", {}).get("receiver_address", {})
        items = raw.get("order_items", [])
        return {
            "id": str(raw.get("id", "")),
            "email": buyer.get("email", ""),
            "financial_status": "paid",
            "total_price": str(raw.get("total_amount", 0)),
            "_ml_shipping_id": str(raw.get("shipping", {}).get("id", "")),
            "line_items": [
                {
                    "product_id": str(item.get("item", {}).get("id", "")),
                    "title": item.get("item", {}).get("title", ""),
                    "quantity": item.get("quantity", 1),
                    "price": str(item.get("unit_price", 0)),
                    "sku": item.get("item", {}).get("seller_custom_field", ""),
                }
                for item in items
            ],
            "shipping_address": {
                "first_name": buyer.get("first_name", ""),
                "last_name": buyer.get("last_name", ""),
                "address1": f"{shipping_addr.get('street_name', '')} {shipping_addr.get('street_number', '')}".strip(),
                "city": shipping_addr.get("city", {}).get("name", ""),
                "province": shipping_addr.get("state", {}).get("name", ""),
                "country": "Brazil",
                "zip": shipping_addr.get("zip_code", ""),
                "phone": buyer.get("phone", {}).get("number", ""),
            },
            "customer": {
                "first_name": buyer.get("first_name", ""),
                "last_name": buyer.get("last_name", ""),
                "email": buyer.get("email", ""),
            },
        }

    def mark_fulfilled(self, order_id: str, tracking_number: str, tracking_company: str = "Correios") -> bool:
        """Informa o codigo de rastreio no ML (Mercado Envios)."""
        if self._demo_mode:
            logger.info(f"[DEMO ML] Pedido {order_id} enviado: {tracking_number}")
            return True

        # Busca shipment_id do pedido
        try:
            order_data = self._get(f"/orders/{order_id}")
            shipment_id = order_data.get("shipping", {}).get("id")
            if not shipment_id:
                return False
            self._post(f"/shipments/{shipment_id}/tracking_number", {
                "tracking_number": tracking_number,
                "status": "shipped",
            })
            return True
        except Exception as e:
            logger.error(f"ML mark_fulfilled error: {e}")
            return False

    def add_demo_order(self, product_platform_id: str, product_title: str, price: float) -> dict:
        """Cria pedido de demo para testar o fluxo."""
        import uuid
        order = {
            "id": f"ML-ORDER-{uuid.uuid4().hex[:8].upper()}",
            "email": "comprador@mercadolivre.com",
            "financial_status": "paid",
            "fulfillment_status": None,
            "total_price": str(price),
            "_ml_shipping_id": f"SHIP-{uuid.uuid4().hex[:8].upper()}",
            "line_items": [{
                "id": f"LI-{uuid.uuid4().hex[:6].upper()}",
                "product_id": product_platform_id,
                "title": product_title,
                "quantity": 1,
                "price": str(price),
                "sku": f"ALI-{product_platform_id}",
            }],
            "shipping_address": {
                "first_name": "Carlos",
                "last_name": "Oliveira",
                "address1": "Rua XV de Novembro, 500",
                "city": "Curitiba",
                "province": "PR",
                "country": "Brazil",
                "zip": "80020-310",
                "phone": "41988776655",
            },
            "customer": {
                "first_name": "Carlos",
                "last_name": "Oliveira",
                "email": "comprador@mercadolivre.com",
            },
            "_source": "mercado_livre",
        }
        self._shared_demo_orders.append(order)
        return order
