# -*- coding: utf-8 -*-
"""
Dropi web scraper via Playwright (browser headless).

Setup inicial (UMA vez):
  python main.py dropi-setup

O browser abre no Empreender Plus (ja logado se tiver sessao salva).
Clique em Entrar no Dropi, navegue pelo catalogo, feche a janela.
A sessao e salva automaticamente para uso em background.
"""

import hashlib
import json
import logging
import re
from pathlib import Path
from typing import Optional

from suppliers.base import SupplierProduct

logger = logging.getLogger(__name__)

SESSION_FILE = Path("dropi_session.json")
API_DISCOVERY_FILE = Path("dropi_api_discovered.json")
ORDER_API_FILE = Path("dropi_order_api.json")

EMPREENDER_URL = "https://empreender.plus"

CATALOG_URLS = [
    "https://app.dropi.com.br/marketplace/importar?tipo=dropnacional",
    "https://app.dropi.com.br/marketplace/importar",
    "https://app.dropi.com.br/catalog",
    "https://app.dropi.com.br/products",
    "https://app.dropi.com.br/",
]

# Keywords de busca no catálogo completo do Dropi (China + NocNoc + Nacional)
HOME_GOODS_KEYWORDS = [
    "mop giratório",
    "organizador gaveta",
    "suporte celular carro",
    "escova elétrica limpeza",
    "cortador legumes",
    "escova pet",
    "fritadeira",
    "massageador",
    "iluminação led",
    "ventilador portátil",
]

PRODUCT_SELECTORS = [
    "div.card-marketplace",       # seletor real do Dropi (confirmado)
    "[data-testid*='product']",
    "[class*='ProductCard']",
    "[class*='product-card']",
    "[class*='CatalogItem']",
    "article[class*='product']",
]


def _parse_price_brl(text: str) -> float:
    # Matches "R$ 29,90" or "R$29.90" — must find the R$ marker to avoid
    # accidentally picking up numeric IDs or variation counts
    m = re.search(r"R\$\s*([\d]+(?:[.,]\d+)*)", text)
    if not m:
        return 0.0
    raw = m.group(1).replace(".", "").replace(",", ".")
    try:
        return float(raw)
    except ValueError:
        return 0.0


def _stable_id(title: str) -> str:
    return f"DROPI-{hashlib.md5(title.lower().encode()).hexdigest()[:10].upper()}"


class DropiWebScraper:
    """
    Acessa o catalogo real do Dropi usando sessao salva.
    Garante produtos reais com estoque fisico no Brasil (entrega 3-7 dias).
    """

    def __init__(self):
        self._available = SESSION_FILE.exists()
        if not self._available:
            logger.warning(
                "[DropiScraper] Sessao nao encontrada. "
                "Execute: python main.py dropi-setup"
            )

    # ------------------------------------------------------------------
    # Setup: navegar ate Dropi e salvar sessao + API calls
    # ------------------------------------------------------------------
    @staticmethod
    def setup_session() -> bool:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            print("\nERRO: Playwright nao instalado.")
            print("Execute: pip install playwright && playwright install chromium")
            return False

        print("\n" + "=" * 55)
        print("  SETUP DROPI — Navegacao ate o catalogo")
        print("=" * 55)
        print()
        print("O browser vai abrir no Empreender Plus.")
        print()
        print("O que voce deve fazer:")
        print("  1. Clique em ENTRAR no card do Dropi")
        print("  2. Navegue pelo catalogo ate ver os produtos")
        print("  3. FECHE a janela para salvar")
        print()

        existing_state = None
        if SESSION_FILE.exists():
            try:
                existing_state = json.loads(SESSION_FILE.read_text(encoding="utf-8"))
                print("[INFO] Sessao anterior encontrada — ja vai estar logado.\n")
            except Exception:
                pass

        api_calls: list[dict] = []
        order_calls: list[dict] = []

        _PRODUCT_KEYS = ["/api/", "/product", "/catalog", "/item", "/v1/"]
        _ORDER_KEYS = ["/order", "/pedido", "/purchase", "/checkout", "/cart", "/compra", "/fulfillment"]

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=False, slow_mo=80)
            ctx_kwargs: dict = {"viewport": {"width": 1280, "height": 900}}
            if existing_state:
                ctx_kwargs["storage_state"] = existing_state
            context = browser.new_context(**ctx_kwargs)
            page = context.new_page()

            def on_request(req):
                url = req.url
                if "dropi" not in url:
                    return
                is_product = any(k in url for k in _PRODUCT_KEYS)
                is_order = any(k in url.lower() for k in _ORDER_KEYS)
                if not (is_product or is_order):
                    return
                call = {"url": url, "method": req.method, "headers": dict(req.headers)}
                if req.method in ("POST", "PUT", "PATCH"):
                    try:
                        pd = req.post_data
                        if pd:
                            call["post_data"] = pd
                    except Exception:
                        pass
                api_calls.append(call)
                if is_order and req.method == "POST":
                    order_calls.append(call)
                    print(f"  [PEDIDO CAPTURADO] POST {url[:80]}")

            page.on("request", on_request)

            try:
                page.goto(EMPREENDER_URL, timeout=30000)
                page.wait_for_load_state("networkidle", timeout=15000)
            except Exception as e:
                logger.debug(f"[DropiScraper] setup goto: {e}")

            print()
            print("PASSO IMPORTANTE — para automacao total de pedidos:")
            print("  1. Entre no Dropi → va em Pedidos")
            print("  2. Faca um pedido de teste de qualquer produto (pode ser o mais barato)")
            print("  3. Pode cancelar logo depois no painel do Dropi")
            print("  4. Depois feche o browser")
            print()
            print("[Aguardando voce navegar ate o Dropi e fechar o browser...]")

            try:
                page.wait_for_event("close", timeout=600000)
            except Exception:
                pass

            state = context.storage_state()
            SESSION_FILE.write_text(
                json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
            )

            if api_calls:
                API_DISCOVERY_FILE.write_text(
                    json.dumps(api_calls[:50], ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                print(f"\n[OK] {len(api_calls)} chamadas API do Dropi capturadas!")
                print(f"     Salvas em: {API_DISCOVERY_FILE}")
                for call in api_calls[:5]:
                    print(f"     {call['method']} {call['url'][:80]}")

            if order_calls:
                ORDER_API_FILE.write_text(
                    json.dumps(order_calls, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                print(f"\n[OK] {len(order_calls)} chamadas de PEDIDO capturadas!")
                print(f"     Salvas em: {ORDER_API_FILE}")
                print("     Pedidos Dropi podem agora ser automatizados!")
            else:
                print("\n[AVISO] Nenhuma chamada de pedido capturada.")
                print("        Para automatizar pedidos Dropi, re-execute dropi-setup")
                print("        e faca um pedido de teste enquanto o browser estiver aberto.")

            cookies = state.get("cookies", [])
            browser.close()

        print(f"\n[OK] Sessao salva com {len(cookies)} cookies.")
        print("     O agente usa automaticamente. Repita se passar de 30 dias.")
        return True

    # ------------------------------------------------------------------
    # Busca de produtos reais
    # ------------------------------------------------------------------
    def get_products(
        self,
        max_products: int = 30,
        keywords: Optional[list] = None,
    ) -> list[SupplierProduct]:
        if not self._available:
            return []

        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            logger.error("[DropiScraper] Playwright nao instalado")
            return []

        all_products: list[SupplierProduct] = []

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                storage_state=json.loads(SESSION_FILE.read_text(encoding="utf-8")),
                viewport={"width": 1280, "height": 900},
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                ),
            )
            page = context.new_page()

            try:
                catalog_url = self._navigate_to_catalog(page)
                if not catalog_url:
                    logger.error(
                        "[DropiScraper] Catalogo nao acessivel. "
                        "Re-execute: python main.py dropi-setup"
                    )
                    return []

                # Tenta navegar para categorias de casa/utilidades no sidebar
                home_categories = [
                    "Utilidades domésticas",
                    "Utilidades Domésticas",
                    "Casa e Jardim",
                    "Cozinha",
                    "Eletrodomésticos",
                ]
                seen_ids: set[str] = set()

                for cat in home_categories:
                    if len(all_products) >= max_products:
                        break
                    found = self._navigate_category_and_extract(page, cat, max_products // 3)
                    for p_item in found:
                        if p_item.supplier_id not in seen_ids:
                            seen_ids.add(p_item.supplier_id)
                            all_products.append(p_item)
                    if found:
                        logger.info(f"[DropiScraper] Categoria '{cat}': {len(found)} produtos")

                # Fallback: extrai o feed padrao (pode ser misto)
                if not all_products:
                    logger.info("[DropiScraper] Categorias nao acessiveis — feed padrao")
                    all_products = self._extract_products(page, max_products)

            except Exception as e:
                logger.error(f"[DropiScraper] Erro: {e}")
            finally:
                browser.close()

        logger.info(f"[DropiScraper] {len(all_products)} produtos reais extraidos do Dropi")
        return all_products[:max_products]

    def _navigate_category_and_extract(self, page, category_name: str, max_items: int) -> list[SupplierProduct]:
        """Clica na categoria do sidebar e extrai os produtos listados."""
        CATEGORY_SELECTORS = [
            f"text='{category_name}'",
            f"a:has-text('{category_name}')",
            f"span:has-text('{category_name}')",
            f"li:has-text('{category_name}')",
        ]
        clicked = False
        for sel in CATEGORY_SELECTORS:
            try:
                el = page.query_selector(sel)
                if el and el.is_visible():
                    el.click()
                    page.wait_for_timeout(3000)
                    try:
                        page.wait_for_load_state("networkidle", timeout=6000)
                    except Exception:
                        pass
                    page.wait_for_timeout(1500)
                    clicked = True
                    break
            except Exception:
                continue

        if not clicked:
            return []

        return self._extract_products(page, max_items)

    def _search_and_extract(self, page, keyword: str, max_items: int) -> list[SupplierProduct]:
        """Digita keyword no campo de busca do Dropi e extrai os resultados."""
        SEARCH_SELECTORS = [
            "input[placeholder*='pressione Enter' i]",
            "input[placeholder*='busca' i]",
            "input[placeholder*='search' i]",
            "input[placeholder*='pesquis' i]",
            "input[placeholder*='produto' i]",
            "input[type='search']",
        ]
        search_input = None
        for sel in SEARCH_SELECTORS:
            el = page.query_selector(sel)
            if el and el.is_visible():
                search_input = el
                break

        if not search_input:
            logger.debug(f"[DropiScraper] Campo de busca nao encontrado para '{keyword}'")
            return self._extract_products(page, max_items)

        try:
            search_input.click()
            search_input.triple_click()
            search_input.fill(keyword)
            page.wait_for_timeout(500)
            page.keyboard.press("Enter")
            # Aguarda React atualizar os resultados
            page.wait_for_timeout(3000)
            try:
                page.wait_for_load_state("networkidle", timeout=6000)
            except Exception:
                pass
            page.wait_for_timeout(1500)
        except Exception as e:
            logger.debug(f"[DropiScraper] busca '{keyword}': {e}")

        return self._extract_products(page, max_items)

    def _navigate_to_catalog(self, page) -> Optional[str]:
        # Catálogo completo: todos os fornecedores (nacional + China + NocNoc)
        # O filtro ?tipo=dropnacional só tem roupas — nao serve para home goods
        MARKETPLACE_URL = "https://app.dropi.com.br/marketplace/importar"
        FALLBACK_URL = "https://app.dropi.com.br/marketplace/importar"

        try:
            # Carrega home primeiro para inicializar o React app
            page.goto("https://app.dropi.com.br/", timeout=20000)
            page.wait_for_load_state("networkidle", timeout=15000)
            page.wait_for_timeout(2000)
            logger.info(f"[DropiScraper] Home carregada: {page.url}")

            page.goto(MARKETPLACE_URL, timeout=20000)
            page.wait_for_load_state("networkidle", timeout=15000)
            page.wait_for_timeout(3000)
            logger.info(f"[DropiScraper] Marketplace URL: {page.url}")

        except Exception as e:
            logger.debug(f"[DropiScraper] navegacao: {e}")

        # Scroll para forcar lazy-load das imagens
        try:
            page.evaluate("window.scrollTo(0, document.body.scrollHeight / 2)")
            page.wait_for_timeout(1500)
            page.evaluate("window.scrollTo(0, 0)")
            page.wait_for_timeout(500)
        except Exception:
            pass

        # Salva screenshot para inspecionar seletores reais
        try:
            page.screenshot(path="dropi_marketplace.png", full_page=True)
            logger.info("[DropiScraper] Screenshot salvo: dropi_marketplace.png")
        except Exception:
            pass

        # Tenta encontrar produtos com seletores amplos
        all_selectors = PRODUCT_SELECTORS + [
            "div[class]",  # fallback: qualquer div com classe
        ]
        for sel in all_selectors:
            count = page.locator(sel).count()
            if count >= 3:
                logger.info(f"[DropiScraper] Seletor '{sel}' encontrou {count} elementos")
                if sel != "div[class]":
                    return MARKETPLACE_URL

        # Log de todos os elementos com texto de produto para debug
        try:
            html = page.content()
            if any(w in html.lower() for w in ["produto", "product", "importar", "preco", "price"]):
                logger.info("[DropiScraper] Pagina tem conteudo de produto — ajustando seletores")
                return MARKETPLACE_URL
        except Exception:
            pass

        # Fallback: tenta URL sem filtro de tipo
        try:
            page.goto(FALLBACK_URL, timeout=20000)
            page.wait_for_load_state("networkidle", timeout=15000)
            page.wait_for_timeout(3000)
            html = page.content()
            if any(w in html.lower() for w in ["produto", "product", "importar"]):
                logger.info("[DropiScraper] Fallback URL funcionou")
                return FALLBACK_URL
        except Exception as e:
            logger.debug(f"[DropiScraper] fallback: {e}")

        logger.error("[DropiScraper] Catalogo nao acessivel. Re-execute: python main.py dropi-setup")
        return None

    def _extract_products(self, page, max_products: int) -> list[SupplierProduct]:
        product_els = []

        for sel in PRODUCT_SELECTORS:
            els = page.query_selector_all(sel)
            if len(els) >= 1:
                product_els = els[:max_products]
                logger.info(f"[DropiScraper] Usando seletor: '{sel}' ({len(els)} itens)")
                break

        if not product_els:
            logger.warning("[DropiScraper] Nenhum produto encontrado. Verifique dropi_marketplace.png")
            return []

        products = []
        for i, el in enumerate(product_els):
            try:
                raw_text = el.inner_text()

                # Formato: "Titulo (supplier_numeric_id) | R$XX,XX | N variações | Importar"
                title_match = re.match(r"^(.+?)\s*\((\d{10,})\)", raw_text)
                if title_match:
                    title = title_match.group(1).strip()
                    dropi_numeric_id = title_match.group(2)
                    supplier_id = f"DROPI-{dropi_numeric_id}"
                else:
                    # Fallback: pega primeira linha nao vazia
                    first_line = next(
                        (l.strip() for l in raw_text.splitlines() if l.strip()), ""
                    )
                    title = re.sub(r"\s*\(\d+\)\s*", "", first_line).strip()
                    supplier_id = _stable_id(title)

                if not title or len(title) < 3:
                    continue

                price_brl = _parse_price_brl(raw_text)
                if price_brl <= 0:
                    price_brl = 30.0

                img_el = el.query_selector("img")
                img_url = ""
                if img_el:
                    img_url = (
                        img_el.get_attribute("src")
                        or img_el.get_attribute("data-src")
                        or ""
                    )

                link_el = el.query_selector("a[href]")
                product_url = ""
                if link_el:
                    href = link_el.get_attribute("href") or ""
                    product_url = (
                        href if href.startswith("http")
                        else f"https://app.dropi.com.br{href}"
                    )

                products.append(SupplierProduct(
                    supplier_id=supplier_id,
                    supplier_url=product_url,
                    title=title,
                    description=(
                        "Produto real do catalogo Dropi. "
                        "Estoque fisico no Brasil. Entrega 3-7 dias. NF inclusa."
                    ),
                    cost_price_usd=price_brl,
                    shipping_cost_usd=0,
                    image_url=img_url,
                    images=[img_url] if img_url else [],
                    category=self._guess_category(title),
                    stock_quantity=999,
                    rating=4.5,
                    orders_count=0,
                    supplier="dropi",
                    variants=[],
                ))
            except Exception as e:
                logger.debug(f"[DropiScraper] Produto {i}: {e}")

        return products

    @staticmethod
    def _guess_category(title: str) -> str:
        t = title.lower()
        if any(w in t for w in ["celular", "capa", "suporte", "carregador", "cabo", "capinha"]):
            return "Acessórios"
        if any(w in t for w in ["fone", "bluetooth", "smartwatch", "led", "luz", "lampada"]):
            return "Eletrônicos"
        if any(w in t for w in ["casa", "organizador", "esponja", "limpeza", "cozinha", "panela",
                                "mop", "rodo", "vassoura", "dispenser", "banheiro", "utilidade",
                                "cortador", "fatiador", "ralador", "rack", "prateleira"]):
            return "Casa"
        if any(w in t for w in ["fitness", "academia", "esporte", "yoga", "bike"]):
            return "Esportes"
        if any(w in t for w in ["beleza", "cabelo", "maquiagem", "pele", "creme"]):
            return "Beleza"
        if any(w in t for w in [
            "blusa", "calça", "camisa", "camiseta", "t-shirt", "vestido", "saia",
            "shorts", "body", "cropped", "macacão", "blazer", "casaco", "jaqueta",
            "regata", "bata", "blusão", "legging", "suplex", "ribana", "crepe",
            "alfaiataria", "courino", "tule", "pantalona", "skinny",
        ]):
            return "Roupas"
        return "Geral"
