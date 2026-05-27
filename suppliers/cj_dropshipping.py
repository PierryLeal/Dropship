# -*- coding: utf-8 -*-
"""
CJ Dropshipping — fornecedor global com armazem no Brasil.
Site: https://cjdropshipping.com
API: https://developers.cjdropshipping.com

Por que CJ para Mercado Livre:
- Armazem proprio no Brasil → entrega 5-12 dias
- Catalogo enorme: mop, organizadores, gadgets, pet, beleza
- Sem minimo de quantidade
- API gratuita com cadastro simples

Como obter credenciais (GRATIS):
  1. Crie conta em cjdropshipping.com
  2. Vá em My CJ > Open API
  3. Use o mesmo email e senha da conta no .env

Variaveis de ambiente:
  CJ_EMAIL=seu@email.com
  CJ_PASSWORD=sua_senha
"""

import logging
import time
import json as _json
from typing import Optional

import requests
from tenacity import retry, stop_after_attempt, wait_exponential

from .base import SupplierProduct

logger = logging.getLogger(__name__)

CJ_API_BASE = "https://developers.cjdropshipping.com/api2.0/v1"

# Keywords otimizadas para produtos LEVES que fecham a conta no frete China->Brasil
# Produtos pesados (mop, organizador grande) nao funcionam economicamente
# Foco: acessorios, gadgets pequenos, utilidades leves (~200g max)
DEFAULT_KEYWORDS = [
    "car phone holder magnetic",     # suporte celular carro — leve, USD 3-8
    "phone stand desk",              # suporte mesa — leve
    "cable organizer clip",          # organizador de cabos — leve, USD 1-4
    "pet hair removal glove",        # luva pelos pet — leve, USD 2-6
    "silicone kitchen spatula",      # espatula silicone — leve
    "electric nail drill",           # manicure eletrica — leve, viral
    "face massage roller",           # rolo massagem facial — leve
    "led ring light phone",          # ring light mini — leve, popular
    "mini fan portable usb",         # mini ventilador — leve
    "travel toothbrush case",        # estojo escova — leve, barato
]


class CJDropshippingClient:
    """
    Cliente para a API CJ Dropshipping v2.0.
    Autentica com email + API Key (gerada em My CJ > Open API).
    """

    def __init__(self, email: str, api_key: str):
        self.email = email
        self.api_key = api_key
        self._access_token: Optional[str] = None
        self._token_expiry: float = 0
        self._demo_mode = not (
            email and api_key
            and "@" in email
            and not api_key.startswith("cole_")
            and len(api_key) > 10
        )

        if self._demo_mode:
            logger.warning("[CJ] Credenciais nao configuradas — MODO DEMO ativo")
            logger.warning("[CJ] Va em cjdropshipping.com > My CJ > Open API > Get API Key")
        else:
            self._authenticate()

    # ------------------------------------------------------------------
    # Autenticacao
    # ------------------------------------------------------------------
    def _authenticate(self) -> bool:
        try:
            resp = requests.post(
                f"{CJ_API_BASE}/authentication/getAccessToken",
                json={"email": self.email, "password": self.api_key},
                timeout=15,
            )
            data = resp.json()
            if data.get("result") and data.get("data"):
                self._access_token = data["data"]["accessToken"]
                self._token_expiry = time.time() + 3600 * 23
                logger.info("[CJ] Autenticado com sucesso")
                return True
            logger.error(f"[CJ] Falha de autenticacao: {data.get('message', 'sem mensagem')}")
        except Exception as e:
            logger.error(f"[CJ] Erro de autenticacao: {e}")
        self._demo_mode = True
        return False

    def _ensure_token(self):
        if self._access_token and time.time() < self._token_expiry:
            return
        self._authenticate()

    @property
    def _headers(self) -> dict:
        return {"CJ-Access-Token": self._access_token or ""}

    # ------------------------------------------------------------------
    # Busca de produtos
    # ------------------------------------------------------------------
    def search_products(
        self,
        keyword: str = "",
        min_price_usd: float = 1.0,
        max_price_usd: float = 40.0,
        page_size: int = 20,
        page: int = 1,
    ) -> list[SupplierProduct]:
        if self._demo_mode:
            return self._demo_products()

        self._ensure_token()
        try:
            time.sleep(1.2)  # respeita limite: 1 req/segundo
            params = {
                "productName": keyword,
                "pageNum": page,
                "pageSize": min(page_size, 50),
                # Sem filtro de pais na API — o filtro por pais retorna resultados
                # incorretos (warehouseCountryCode) ou quase nada (countryCode).
                # Filtramos manualmente por shippingCountryCodes abaixo.
            }
            resp = requests.get(
                f"{CJ_API_BASE}/product/list",
                headers=self._headers,
                params=params,
                timeout=20,
            )
            data = resp.json()

            if not data.get("result"):
                logger.warning(f"[CJ] Busca '{keyword}': {data.get('message')}")
                return []

            raw_list = data.get("data", {}).get("list", [])
            results = []
            for raw in raw_list:
                try:
                    price = float(raw.get("sellPrice") or raw.get("productPrice") or 0)
                    if price < min_price_usd or price > max_price_usd:
                        continue
                    # Aceita armazem CN (frete global a partir da China, ~20 dias para BR)
                    # Rejeita AU/US/GB/DE (armazens regionais que nao enviam ao Brasil eficientemente)
                    countries = raw.get("shippingCountryCodes") or []
                    if countries and "CN" not in countries and "BR" not in countries:
                        continue
                    results.append(self._parse_product(raw))
                except Exception as e:
                    logger.debug(f"[CJ] parse erro: {e}")

            logger.info(f"[CJ] '{keyword}': {len(results)} produtos (de {len(raw_list)} total)")
            return results

        except Exception as e:
            logger.error(f"[CJ] search_products erro: {e}")
            return []

    def get_product_detail(self, pid: str) -> Optional[SupplierProduct]:
        if self._demo_mode:
            demos = self._demo_products()
            return demos[0] if demos else None
        self._ensure_token()
        try:
            resp = requests.get(
                f"{CJ_API_BASE}/product/query",
                headers=self._headers,
                params={"pid": pid.replace("CJ-", "")},
                timeout=15,
            )
            data = resp.json()
            if data.get("result") and data.get("data"):
                return self._parse_product(data["data"])
        except Exception as e:
            logger.error(f"[CJ] get_product_detail erro: {e}")
        return None

    # ------------------------------------------------------------------
    # Pedidos automáticos (fulfillment)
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
        Faz o pedido automaticamente no CJ com o endereço do cliente ML.
        Retorna o CJ order ID ou None em caso de erro.
        Requer saldo na carteira CJ (cjdropshipping.com > Wallet).
        """
        if self._demo_mode:
            import uuid
            demo_id = f"CJ-DEMO-{uuid.uuid4().hex[:8].upper()}"
            logger.info(f"[CJ DEMO] Pedido criado: {demo_id}")
            return demo_id

        self._ensure_token()
        pid = supplier_id.replace("CJ-", "")

        # Busca variant ID do produto (usa o primeiro disponível)
        vid = self._get_default_vid(pid)

        # Formata telefone: garante +55 para BR
        phone = customer_phone.strip().replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
        if country_code == "BR" and not phone.startswith("+"):
            if phone.startswith("55") and len(phone) >= 12:
                phone = f"+{phone}"
            else:
                phone = f"+55{phone}"

        # Consulta método de envio disponível para este produto → BR
        logistic_name = self._get_shipping_method(vid or pid, uses_vid=bool(vid),
                                                   to_country=country_code)
        if not logistic_name:
            logger.error(f"[CJ] Nenhum frete disponível para {supplier_id} → {country_code}")
            return None

        payload = {
            "orderNumber": str(ml_order_id),
            "fromCountryCode": "CN",
            "shippingZip": zip_code.replace("-", ""),
            "shippingCountryCode": country_code,
            "shippingPhone": phone,
            "shippingCustomerName": customer_name[:60],
            "shippingAddress": address[:200],
            "shippingCity": city[:60],
            "shippingProvince": self._state_abbr(province),
            "logisticName": logistic_name,
            "remark": remark[:200] if remark else "Dropship order from Mercado Livre Brazil",
            "products": [{"vid": vid, "quantity": quantity}] if vid else
                        [{"pid": pid, "quantity": quantity}],
        }

        try:
            resp = requests.post(
                f"{CJ_API_BASE}/shopping/order/createOrder",
                headers=self._headers,
                json=payload,
                timeout=30,
            )
            data = resp.json()
            if data.get("result") and data.get("data"):
                cj_order_id = str(data["data"].get("orderId", ""))
                logger.info(
                    f"[CJ] Pedido criado: {cj_order_id} | ML ordem {ml_order_id} "
                    f"| frete: {logistic_name}"
                )
                return cj_order_id
            else:
                logger.error(f"[CJ] place_order falhou: {data.get('message')} | payload={payload}")
                return None
        except Exception as e:
            logger.error(f"[CJ] place_order erro: {e}")
            return None

    def get_order_tracking(self, cj_order_id: str) -> Optional[dict]:
        """
        Retorna {'number': 'BR...', 'company': 'China Post'} quando disponível,
        ou None se o pedido ainda não foi despachado.
        """
        if self._demo_mode:
            return {"number": f"BR{cj_order_id[:10]}CN", "company": "China Post"}

        self._ensure_token()
        try:
            resp = requests.get(
                f"{CJ_API_BASE}/shopping/order/getOrderDetail",
                headers=self._headers,
                params={"orderId": cj_order_id},
                timeout=15,
            )
            data = resp.json()
            if not (data.get("result") and data.get("data")):
                return None
            order_data = data["data"]
            tracking = order_data.get("trackingNumber") or order_data.get("trackNumber")
            if tracking:
                return {
                    "number": tracking,
                    "company": order_data.get("logisticName") or "China Post",
                }
            return None
        except Exception as e:
            logger.error(f"[CJ] get_order_tracking erro: {e}")
            return None

    def _get_default_vid(self, pid: str) -> Optional[str]:
        """Retorna o variant ID mais barato do produto para usar no pedido."""
        try:
            resp = requests.get(
                f"{CJ_API_BASE}/product/query",
                headers=self._headers,
                params={"pid": pid},
                timeout=15,
            )
            data = resp.json()
            variants = data.get("data", {}).get("variants") or []
            if not variants:
                return None
            # Ordena por preço e pega o mais barato disponível
            variants.sort(key=lambda v: float(v.get("variantSellPrice") or v.get("variantPrice") or 0))
            return str(variants[0].get("vid") or variants[0].get("variantId") or "")
        except Exception:
            return None

    @staticmethod
    def _state_abbr(province: str) -> str:
        """Converte nome de estado brasileiro para sigla de 2 letras."""
        STATES = {
            "Acre": "AC", "Alagoas": "AL", "Amapá": "AP", "Amazonas": "AM",
            "Bahia": "BA", "Ceará": "CE", "Distrito Federal": "DF",
            "Espírito Santo": "ES", "Goiás": "GO", "Maranhão": "MA",
            "Mato Grosso": "MT", "Mato Grosso do Sul": "MS", "Minas Gerais": "MG",
            "Pará": "PA", "Paraíba": "PB", "Paraná": "PR", "Pernambuco": "PE",
            "Piauí": "PI", "Rio de Janeiro": "RJ", "Rio Grande do Norte": "RN",
            "Rio Grande do Sul": "RS", "Rondônia": "RO", "Roraima": "RR",
            "Santa Catarina": "SC", "São Paulo": "SP", "Sergipe": "SE",
            "Tocantins": "TO",
        }
        p = province.strip()
        if len(p) == 2:
            return p.upper()
        return STATES.get(p, p[:2].upper())

    def _get_shipping_method(self, vid_or_pid: str, uses_vid: bool, to_country: str = "BR") -> Optional[str]:
        """
        Consulta o CJ freight API e retorna o primeiro método de envio disponível.
        Preferência: métodos econômicos com rastreio (CJPacket, Yanwen, etc.).
        Retorna None se nenhum método disponível.
        """
        try:
            time.sleep(1.2)
            if uses_vid:
                products_payload = [{"vid": vid_or_pid, "quantity": 1}]
            else:
                products_payload = [{"pid": vid_or_pid, "quantity": 1}]

            resp = requests.post(
                f"{CJ_API_BASE}/logistic/freightCalculate",
                headers=self._headers,
                json={
                    "startCountryCode": "CN",
                    "endCountryCode": to_country,
                    "products": products_payload,
                },
                timeout=20,
            )
            data = resp.json()
            if not (data.get("result") and data.get("data")):
                logger.warning(f"[CJ] Frete {vid_or_pid}→{to_country}: {data.get('message')}")
                return None

            options = data["data"]
            if not options:
                return None

            # Prefere métodos com rastreio; evita "unregistered" (sem rastreio)
            PREFERRED = ["CJPacket", "Yanwen", "PostNL", "CJePacket", "USPS", "EMS"]
            for pref in PREFERRED:
                for opt in options:
                    name = opt.get("logisticName") or ""
                    if pref.lower() in name.lower():
                        logger.info(f"[CJ] Frete selecionado: {name} (USD {opt.get('freight', '?')})")
                        return name

            # Fallback: qualquer opção disponível
            first = options[0].get("logisticName")
            logger.info(f"[CJ] Frete fallback: {first}")
            return first

        except Exception as e:
            logger.error(f"[CJ] _get_shipping_method erro: {e}")
            return None

    # ------------------------------------------------------------------
    # Parsing
    # ------------------------------------------------------------------
    def _parse_product(self, raw: dict) -> SupplierProduct:
        pid = str(raw.get("pid") or raw.get("productId") or "")
        # productName vem como JSON array "[\"Flat\",\"Mop\"]" — usa productNameEn
        title = (raw.get("productNameEn") or raw.get("productName") or "")[:120]
        # Remove colchetes caso o fallback ainda venha como array string
        if title.startswith("["):
            try:
                parts = _json.loads(title)
                title = " ".join(parts) if isinstance(parts, list) else title
            except Exception:
                title = title.strip("[]\"'")
        desc = raw.get("productDescription") or title
        price_usd = float(raw.get("sellPrice") or raw.get("productPrice") or 0)

        img = raw.get("productImage") or raw.get("productImg") or ""
        images = [img] if img else []

        # CJ pode retornar lista de imagens em variants
        for v in raw.get("variants") or []:
            vi = v.get("variantImage") or ""
            if vi and vi not in images:
                images.append(vi)

        return SupplierProduct(
            supplier_id=f"CJ-{pid}",
            supplier_url=f"https://cjdropshipping.com/product/-p-{pid}.html",
            title=title,
            description=desc[:500],
            cost_price_usd=price_usd,
            shipping_cost_usd=8.0,  # frete China->Brasil (~USD 8-12 para itens leves, ~20 dias)
            image_url=images[0] if images else "",
            images=images[:8],
            category=self._map_category(raw.get("categoryName") or ""),
            stock_quantity=9999,
            rating=float(raw.get("productRating") or 4.5),
            orders_count=int(raw.get("productSales") or 0),
            supplier="cj_dropshipping",
            variants=[],
        )

    @staticmethod
    def _map_category(cj_cat: str) -> str:
        c = cj_cat.lower()
        if any(w in c for w in ["home", "garden", "kitchen", "house", "cleaning", "bathroom"]):
            return "Casa"
        if any(w in c for w in ["electronic", "phone", "computer", "audio", "camera"]):
            return "Eletrônicos"
        if any(w in c for w in ["car", "auto", "vehicle", "motorcycle"]):
            return "Acessórios"
        if any(w in c for w in ["sport", "outdoor", "fitness", "yoga", "camping"]):
            return "Esportes"
        if any(w in c for w in ["beauty", "health", "hair", "skin", "personal"]):
            return "Beleza"
        if any(w in c for w in ["pet", "animal", "dog", "cat"]):
            return "Pet"
        return "Casa"

    # ------------------------------------------------------------------
    # Demo (sem credenciais)
    # ------------------------------------------------------------------
    def _demo_products(self) -> list[SupplierProduct]:
        return [
            SupplierProduct(
                supplier_id="CJ-DEMO-MOP001",
                supplier_url="https://cjdropshipping.com/product/demo-mop",
                title="Mop Giratório 360 com Balde Espremedor e Cabo Telescópico",
                description="Mop giratório profissional. Sistema de centrifugação automática. Cabo ajustável 120cm. Refil lavável e reutilizável. Ideal para pisos laminados, cerâmica e mármore.",
                cost_price_usd=7.50,
                shipping_cost_usd=2.0,
                image_url="https://picsum.photos/seed/mop360/400/400",
                images=["https://picsum.photos/seed/mop360/400/400"],
                category="Casa",
                stock_quantity=9999,
                rating=4.8,
                orders_count=18400,
                supplier="cj_dropshipping",
                variants=[],
            ),
            SupplierProduct(
                supplier_id="CJ-DEMO-MOP002",
                supplier_url="https://cjdropshipping.com/product/demo-mop2",
                title="Rodo Mop Flat com Refil Microfibra Lavável Limpeza Seca e Úmida",
                description="Rodo flat com cabo giratório 360°. Refil de microfibra lavável até 500 vezes. Funciona seco e úmido. Sem necessidade de balde.",
                cost_price_usd=5.80,
                shipping_cost_usd=1.8,
                image_url="https://picsum.photos/seed/rodohome/400/400",
                images=["https://picsum.photos/seed/rodohome/400/400"],
                category="Casa",
                stock_quantity=9999,
                rating=4.7,
                orders_count=9200,
                supplier="cj_dropshipping",
                variants=[],
            ),
            SupplierProduct(
                supplier_id="CJ-DEMO-ORG001",
                supplier_url="https://cjdropshipping.com/product/demo-organizer",
                title="Kit Organizador de Gaveta Modular 8 Peças Ajustável",
                description="Divisórias modulares para gavetas. 8 tamanhos diferentes. Material ABS resistente. Encaixe sem cola. Ideal para meias, cutelaria, cosméticos.",
                cost_price_usd=4.90,
                shipping_cost_usd=1.5,
                image_url="https://picsum.photos/seed/organizer8/400/400",
                images=["https://picsum.photos/seed/organizer8/400/400"],
                category="Casa",
                stock_quantity=9999,
                rating=4.6,
                orders_count=12700,
                supplier="cj_dropshipping",
                variants=[],
            ),
            SupplierProduct(
                supplier_id="CJ-DEMO-SUP001",
                supplier_url="https://cjdropshipping.com/product/demo-suporte",
                title="Suporte Veicular Magnético Universal Painel e Grade de Ar",
                description="Suporte magnético para celular no carro. Rotação 360°. Imã de neodímio forte. Compatível com todos os celulares com ou sem capa.",
                cost_price_usd=3.20,
                shipping_cost_usd=1.0,
                image_url="https://picsum.photos/seed/suveiculo/400/400",
                images=["https://picsum.photos/seed/suveiculo/400/400"],
                category="Acessórios",
                stock_quantity=9999,
                rating=4.8,
                orders_count=34100,
                supplier="cj_dropshipping",
                variants=[],
            ),
            SupplierProduct(
                supplier_id="CJ-DEMO-ESC001",
                supplier_url="https://cjdropshipping.com/product/demo-escova",
                title="Escova Elétrica Rotativa de Limpeza 5 Cabeças Recarregável USB",
                description="Escova limpeza multiuso. 5 cabeças intercambiáveis. Motor 5W. Recarregável USB-C. IPX7 à prova dágua. Para azulejo, banheiro, cozinha, carro.",
                cost_price_usd=9.80,
                shipping_cost_usd=2.5,
                image_url="https://picsum.photos/seed/escovalimpeza/400/400",
                images=["https://picsum.photos/seed/escovalimpeza/400/400"],
                category="Casa",
                stock_quantity=9999,
                rating=4.7,
                orders_count=6800,
                supplier="cj_dropshipping",
                variants=[],
            ),
            SupplierProduct(
                supplier_id="CJ-DEMO-COR001",
                supplier_url="https://cjdropshipping.com/product/demo-cortador",
                title="Cortador Fatiador Ralador de Legumes Mandoline 6 em 1 Inox",
                description="Mandoline multifunção. 6 tipos de corte: fatiador, ralador fino/grosso, julienne, ondulado e cubo. Lâmina inox. Inclui luva de proteção.",
                cost_price_usd=6.20,
                shipping_cost_usd=1.8,
                image_url="https://picsum.photos/seed/mandoline/400/400",
                images=["https://picsum.photos/seed/mandoline/400/400"],
                category="Casa",
                stock_quantity=9999,
                rating=4.5,
                orders_count=9300,
                supplier="cj_dropshipping",
                variants=[],
            ),
            SupplierProduct(
                supplier_id="CJ-DEMO-PET001",
                supplier_url="https://cjdropshipping.com/product/demo-pet",
                title="Luva Escova Removedora de Pelos de Pet Silicone Dupla Face",
                description="Luva de silicone para banho e escovação de cães e gatos. Remove pelos soltos com eficiência. Ambidestra. Lavável. Serve para cão e gato.",
                cost_price_usd=3.80,
                shipping_cost_usd=1.2,
                image_url="https://picsum.photos/seed/petluva/400/400",
                images=["https://picsum.photos/seed/petluva/400/400"],
                category="Pet",
                stock_quantity=9999,
                rating=4.7,
                orders_count=21500,
                supplier="cj_dropshipping",
                variants=[],
            ),
            SupplierProduct(
                supplier_id="CJ-DEMO-COZ001",
                supplier_url="https://cjdropshipping.com/product/demo-dispenser",
                title="Dispenser Porta Detergente e Esponja de Cozinha 2 em 1",
                description="Porta detergente com dosador + suporte para esponja integrado. Capacidade 500ml. ABS + silicone. Base antiderrapante. Não risca a bancada.",
                cost_price_usd=4.50,
                shipping_cost_usd=1.5,
                image_url="https://picsum.photos/seed/dispensercoz/400/400",
                images=["https://picsum.photos/seed/dispensercoz/400/400"],
                category="Casa",
                stock_quantity=9999,
                rating=4.6,
                orders_count=7600,
                supplier="cj_dropshipping",
                variants=[],
            ),
        ]
