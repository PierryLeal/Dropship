"""
Dropi Brasil — plataforma de dropshipping com fornecedores nacionais.
Site: https://dropi.com.br

Por que usar Dropi para Mercado Livre:
- Fornecedores BRASILEIROS = entrega 3-7 dias (essencial para ML)
- Preco de atacado sem minimo de quantidade
- Nota fiscal incluida (produto sai do deposito no Brasil)
- Integracao com varios canais

Como obter credenciais:
  1. Crie conta em dropi.com.br
  2. Vá em Minha Conta > Integracoes > API
  3. Copie DROPI_API_TOKEN para o .env

IMPORTANTE: Sem Dropi, use AliExpress — mas o prazo de entrega (30-45 dias)
pode gerar reclamacoes no ML e baixar sua reputacao.
"""

import json
import logging
from pathlib import Path
from typing import Optional

import requests
from tenacity import retry, stop_after_attempt, wait_exponential

from .base import SupplierProduct

DROPI_ORDER_API_FILE = Path("dropi_order_api.json")

logger = logging.getLogger(__name__)

# Endpoints tentados em ordem ate um responder com 200
_DROPI_CANDIDATES = [
    "https://api.dropi.com.br/api/v1",
    "https://api.dropi.com.br/v1",
    "https://api.dropi.com.br",
    "https://dropi.com.br/api/v1",
    "https://dropi.com.br/api",
]


def _discover_endpoint(api_token: str) -> Optional[str]:
    """Testa os endpoints candidatos e retorna o primeiro que responder 200."""
    headers = {"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}
    for base in _DROPI_CANDIDATES:
        try:
            resp = requests.get(f"{base}/products", headers=headers, params={"limit": 1}, timeout=8)
            if resp.status_code in (200, 401):
                logger.info(f"[Dropi] Endpoint encontrado: {base} (status {resp.status_code})")
                return base if resp.status_code == 200 else None
        except Exception as e:
            logger.debug(f"[Dropi] {base} nao respondeu: {e}")
    logger.warning("[Dropi] Nenhum endpoint API respondeu — usando modo DEMO")
    return None


class DropiClient:
    def __init__(self, api_token: str):
        self.api_token = api_token
        self._api_base: Optional[str] = None
        self._demo_mode = not bool(api_token)

        if not self._demo_mode:
            self._api_base = _discover_endpoint(api_token)
            if not self._api_base:
                self._demo_mode = True
                logger.warning("[Dropi] API indisponivel — MODO DEMO ativado")
        else:
            logger.warning("[Dropi] Token nao configurado — MODO DEMO ativado")

    @property
    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_token}", "Content-Type": "application/json"}

    def _get(self, path: str, params: dict = None) -> dict:
        resp = requests.get(f"{self._api_base}{path}", headers=self._headers, params=params, timeout=15)
        resp.raise_for_status()
        return resp.json()

    def _post(self, path: str, payload: dict) -> dict:
        resp = requests.post(f"{self._api_base}{path}", headers=self._headers, json=payload, timeout=15)
        resp.raise_for_status()
        return resp.json()

    # ------------------------------------------------------------------
    # Busca de produtos
    # ------------------------------------------------------------------
    def search_products(
        self,
        keywords: str = "",
        category: str = "",
        min_price: float = 0,
        max_price: float = 999,
        page: int = 1,
        page_size: int = 20,
    ) -> list[SupplierProduct]:
        # 1. Tenta API real
        if not self._demo_mode:
            try:
                params = {"q": keywords, "page": page, "limit": page_size}
                if category:
                    params["category"] = category
                data = self._get("/products", params)
                products = data.get("data", [])
                if products:
                    return [self._parse_product(p) for p in products if min_price <= p.get("price", 0) <= max_price]
            except Exception as e:
                logger.warning(f"[Dropi] API falhou: {e}")

        # 2. Tenta web scraper (produtos reais via browser)
        try:
            from suppliers.dropi_scraper import DropiWebScraper
            scraper = DropiWebScraper()
            if scraper._available:
                products = scraper.get_products(max_products=page_size)
                if products:
                    return [p for p in products if min_price <= p.cost_price_usd <= max_price]
        except Exception as e:
            logger.debug(f"[Dropi] Scraper: {e}")

        # 3. Demo como ultimo recurso
        logger.info("[Dropi] Usando produtos demo — execute 'python main.py dropi-setup' para produtos reais")
        return self._demo_products(keywords)

    def get_product_detail(self, product_id: str) -> Optional[SupplierProduct]:
        if self._demo_mode:
            return self._demo_products("demo")[0]
        try:
            data = self._get(f"/products/{product_id}")
            return self._parse_product(data)
        except Exception as e:
            logger.error(f"Dropi get_product error: {e}")
            return None

    def _parse_product(self, raw: dict) -> SupplierProduct:
        images = raw.get("images", []) or []
        image_urls = [img if isinstance(img, str) else img.get("url", "") for img in images]
        return SupplierProduct(
            supplier_id=str(raw.get("id", "")),
            supplier_url=raw.get("url", ""),
            title=raw.get("name", raw.get("title", "")),
            description=raw.get("description", ""),
            cost_price_usd=0,
            shipping_cost_usd=0,
            image_url=image_urls[0] if image_urls else "",
            images=image_urls,
            category=raw.get("category", "Geral"),
            stock_quantity=int(raw.get("stock", 999)),
            rating=float(raw.get("rating", 4.5)),
            orders_count=int(raw.get("sales", 0)),
            supplier="dropi",
            variants=[],
        )

    # ------------------------------------------------------------------
    # Pedidos (encaminhamento)
    # ------------------------------------------------------------------
    def place_order(
        self,
        ml_order_id: str,
        supplier_id: str,
        quantity: int,
        customer_name: str,
        customer_phone: str,
        address: str,
        city: str,
        province: str,
        zip_code: str,
        country_code: str = "BR",
        remark: str = "",
    ) -> Optional[str]:
        """
        Faz pedido automático no Dropi usando API interna capturada via dropi-setup.
        Retorna o ID do pedido Dropi ou None se falhar.
        """
        if self._demo_mode:
            import uuid
            dropi_id = f"DROPI-DEMO-{uuid.uuid4().hex[:8].upper()}"
            logger.info(f"[DEMO Dropi] Pedido simulado: {dropi_id}")
            return dropi_id

        captured = self._load_captured_order_api()
        if not captured:
            logger.warning(
                "[Dropi] dropi_order_api.json não encontrado. "
                "Execute: python main.py dropi-setup e faça um pedido de teste."
            )
            return None

        endpoint = captured["url"]
        # Usa apenas headers de autenticação (descarta headers do browser que não se aplicam)
        auth_headers = {
            k: v for k, v in captured.get("headers", {}).items()
            if k.lower() in ("authorization", "cookie", "x-token", "x-api-key",
                             "x-session-token", "token", "bearer", "content-type")
        }
        auth_headers.setdefault("content-type", "application/json")

        dropi_product_id = supplier_id.replace("DROPI-", "")

        # Payload padrão Dropi — se o template capturado revelar campos diferentes,
        # ajuste aqui depois de inspecionar dropi_order_api.json
        payload = self._build_payload(
            dropi_product_id, quantity, ml_order_id,
            customer_name, customer_phone, address, city, province, zip_code,
            captured.get("post_data"),
        )

        try:
            resp = requests.post(endpoint, headers=auth_headers, json=payload, timeout=20)
            data = resp.json()
            order_id = (
                data.get("id")
                or data.get("order_id")
                or data.get("orderId")
                or (data.get("data") or {}).get("id")
            )
            if order_id:
                logger.info(f"[Dropi] Pedido criado: {order_id} | ML {ml_order_id}")
                return str(order_id)
            logger.error(f"[Dropi] place_order sem ID na resposta: {data}")
            return None
        except Exception as e:
            logger.error(f"[Dropi] place_order erro: {e}")
            return None

    def _load_captured_order_api(self) -> Optional[dict]:
        """Lê o primeiro POST de pedido capturado durante o dropi-setup."""
        if not DROPI_ORDER_API_FILE.exists():
            return None
        try:
            calls = json.loads(DROPI_ORDER_API_FILE.read_text(encoding="utf-8"))
            for call in calls:
                if call.get("method") == "POST":
                    return call
        except Exception as e:
            logger.error(f"[Dropi] Erro ao ler {DROPI_ORDER_API_FILE}: {e}")
        return None

    def _build_payload(
        self,
        product_id: str,
        quantity: int,
        platform_order_id: str,
        customer_name: str,
        phone: str,
        address: str,
        city: str,
        province: str,
        zip_code: str,
        post_data_template: Optional[str] = None,
    ) -> dict:
        """
        Monta o payload do pedido. Se tivermos um template capturado, usamos
        sua estrutura como referência (os nomes de campo exatos do Dropi).
        """
        base = {
            "external_id": platform_order_id,
            "items": [{"product_id": product_id, "quantity": quantity}],
            "shipping_address": {
                "name": customer_name,
                "street": address,
                "city": city,
                "state": province[:2].upper() if len(province) > 2 else province.upper(),
                "zipcode": zip_code.replace("-", ""),
                "phone": phone,
                "country": "BR",
            },
        }

        if not post_data_template:
            return base

        try:
            template = json.loads(post_data_template)
            # Detecta variações nos nomes de campo e adapta
            addr_key = next(
                (k for k in template if "ship" in k.lower() or "address" in k.lower() or "endereco" in k.lower()),
                None,
            )
            if addr_key and isinstance(template[addr_key], dict):
                addr_template = template[addr_key]
                addr_mapped = {}
                for field, value in base["shipping_address"].items():
                    # Procura equivalente no template (name, street, city, state, zipcode, phone)
                    match = next((k for k in addr_template if field in k.lower()), field)
                    addr_mapped[match] = value
                base[addr_key] = addr_mapped

            items_key = next((k for k in template if "item" in k.lower() or "product" in k.lower()), None)
            if items_key and isinstance(template.get(items_key), list) and template[items_key]:
                item_template = template[items_key][0]
                pid_key = next((k for k in item_template if "product" in k.lower() or "id" in k.lower()), "product_id")
                qty_key = next((k for k in item_template if "qty" in k.lower() or "quant" in k.lower()), "quantity")
                base[items_key] = [{pid_key: product_id, qty_key: quantity}]
        except Exception as e:
            logger.debug(f"[Dropi] Não foi possível adaptar template: {e}")

        return base

    def get_order_tracking(self, dropi_order_id: str) -> Optional[dict]:
        """Busca rastreio de um pedido Dropi."""
        if self._demo_mode:
            return {"number": f"BR{dropi_order_id[:10]}SP", "company": "Correios"}
        try:
            data = self._get(f"/orders/{dropi_order_id}")
            tracking = data.get("tracking_code")
            if tracking:
                return {"number": tracking, "company": data.get("carrier", "Correios")}
            return None
        except Exception as e:
            logger.error(f"Dropi get_tracking error: {e}")
            return None

    # ------------------------------------------------------------------
    # Demo
    # ------------------------------------------------------------------
    def _demo_products(self, keywords: str) -> list[SupplierProduct]:
        return [
            SupplierProduct(
                supplier_id="DROPI-001",
                supplier_url="https://dropi.com.br/produto/demo-001",
                title="Suporte Veicular Magnetico para Celular 360 graus",
                description="Suporte magnetico universal para painel do carro. Compativel com todos os celulares. Instalacao em segundos.",
                cost_price_usd=0,
                shipping_cost_usd=0,
                image_url="https://picsum.photos/seed/suporte/400/400",
                images=["https://picsum.photos/seed/suporte/400/400"],
                category="Acessórios",
                stock_quantity=500,
                rating=4.7,
                orders_count=3200,
                supplier="dropi",
            ),
            SupplierProduct(
                supplier_id="DROPI-002",
                supplier_url="https://dropi.com.br/produto/demo-002",
                title="Esponja Magica Multiuso Limpeza Sem Detergente",
                description="Esponja que limpa qualquer superficie sem precisar de produto de limpeza. Reutilizavel ate 100 vezes.",
                cost_price_usd=0,
                shipping_cost_usd=0,
                image_url="https://picsum.photos/seed/esponja/400/400",
                images=["https://picsum.photos/seed/esponja/400/400"],
                category="Casa",
                stock_quantity=1000,
                rating=4.8,
                orders_count=8900,
                supplier="dropi",
            ),
            SupplierProduct(
                supplier_id="DROPI-003",
                supplier_url="https://dropi.com.br/produto/demo-003",
                title="Capa Protetora com Carteira para iPhone e Samsung",
                description="Capa 2 em 1 com compartimento para cartao e dinheiro. Material premium, resistente a quedas.",
                cost_price_usd=0,
                shipping_cost_usd=0,
                image_url="https://picsum.photos/seed/capa/400/400",
                images=["https://picsum.photos/seed/capa/400/400"],
                category="Acessórios",
                stock_quantity=300,
                rating=4.6,
                orders_count=4100,
                supplier="dropi",
            ),
        ]
