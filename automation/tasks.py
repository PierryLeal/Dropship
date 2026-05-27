"""
Tarefas agendadas de automacao.
Cada funcao e executada pelo APScheduler em background.
Plataformas: Mercado Livre, TikTok Shop, Shopify
Fornecedores: Dropi (BR, entrega rapida) e AliExpress (internacional)
"""

import json
import logging
from datetime import date, datetime

from config import settings
from database.connection import SessionLocal
from database.models import PriceHistory, Product, ProductStatus
from notifications.telegram import TelegramNotifier
from orders.manager import OrderManager
from platforms.shopify_client import ShopifyClient
from platforms.tiktok_shop import TikTokShopClient
from platforms.mercadolivre import MercadoLivreClient
from pricing.engine import PricingEngine
from suppliers.dropi import DropiClient
from suppliers.cj_dropshipping import CJDropshippingClient
from analytics.reports import AnalyticsEngine

logger = logging.getLogger(__name__)
notifier = TelegramNotifier()


def _get_clients():
    shopify = ShopifyClient(settings.shopify_shop_url, settings.shopify_access_token)
    tiktok = TikTokShopClient(
        settings.tiktok_app_key, settings.tiktok_app_secret,
        settings.tiktok_access_token, settings.tiktok_shop_id,
    )
    ml = MercadoLivreClient(
        settings.ml_client_id, settings.ml_client_secret,
        settings.ml_access_token, settings.ml_refresh_token,
    )
    dropi = DropiClient(settings.dropi_api_token)
    cj = CJDropshippingClient(settings.cj_email, settings.cj_api_key)
    pricing = PricingEngine()
    return shopify, tiktok, ml, dropi, cj, pricing


def _get_order_manager(db):
    """Cria o OrderManager com ML + CJ + Dropi para fulfillment automático."""
    ml = MercadoLivreClient(
        settings.ml_client_id, settings.ml_client_secret,
        settings.ml_access_token, settings.ml_refresh_token,
    )
    cj = CJDropshippingClient(settings.cj_email, settings.cj_api_key)
    dropi = DropiClient(settings.dropi_api_token)
    return OrderManager(ml_client=ml, cj_client=cj, notifier=notifier, db=db, dropi_client=dropi)


def _update_price_on_platform(shopify, tiktok, ml, platform_id: str, price: float):
    """Roteia a atualizacao de preco para a plataforma correta pelo prefixo do ID."""
    if not platform_id:
        return
    if platform_id.startswith("TTSHOP-") or platform_id.startswith("TT-"):
        tiktok.update_product_price(platform_id, price)
    elif platform_id.startswith("MLB"):
        ml.update_product_price(platform_id, price)
    else:
        shopify.update_product_price(platform_id, price)


# ------------------------------------------------------------------
# Tarefa 1: Sincronizacao de precos (a cada 6h)
# ------------------------------------------------------------------
def task_sync_products():
    logger.info("[>] [Tarefa] Sincronizando produtos com fornecedor...")
    shopify, tiktok, ml, dropi, cj, pricing = _get_clients()

    with SessionLocal() as db:
        products = db.query(Product).filter(Product.status == ProductStatus.ACTIVE).all()
        updated = 0

        for product in products:
            if product.supplier == "dropi":
                detail = dropi.get_product_detail(product.supplier_id)
                if not detail:
                    continue
                new_cost_brl = detail.cost_price_usd
                new_selling = pricing._psychological_price(new_cost_brl * settings.default_markup)
            elif product.supplier == "cj_dropshipping":
                detail = cj.get_product_detail(product.supplier_id)
                if not detail:
                    continue
                result = pricing.calculate(detail.cost_price_usd, detail.shipping_cost_usd)
                new_cost_brl = result.cost_brl
                new_selling = result.selling_price
            else:
                continue

            if abs(new_selling - (product.selling_price or 0)) > 1.0:
                old_price = product.selling_price or 0
                product.cost_price_brl = new_cost_brl
                product.selling_price = new_selling
                _update_price_on_platform(shopify, tiktok, ml, product.platform_id, new_selling)
                db.add(PriceHistory(
                    product_id=product.id, old_price=old_price, new_price=new_selling,
                    reason="Custo do fornecedor alterado",
                ))
                notifier.notify_price_update(product.title, old_price, new_selling, "Custo do fornecedor alterado")
                updated += 1

            product.last_synced_at = datetime.utcnow()

        db.commit()
        logger.info(f"[OK] [Tarefa] {len(products)} verificados, {updated} precos atualizados")


# ------------------------------------------------------------------
# Tarefa 2: Processar novos pedidos (a cada 30min)
# ------------------------------------------------------------------
def task_process_orders():
    """
    Detecta pedidos pagos no ML e faz o pedido no CJ automaticamente.
    Sem intervenção humana para produtos CJ.
    Produtos Dropi: alerta Telegram para ação manual.
    """
    logger.info("[>] [Tarefa] Processando pedidos ML...")

    with SessionLocal() as db:
        manager = _get_order_manager(db)
        processed = manager.process_new_orders()
        for order in processed:
            notifier.notify_new_order(order)
        logger.info(f"[OK] [Tarefa] {len(processed)} pedidos processados")


# ------------------------------------------------------------------
# Tarefa 3: Atualizar rastreios (a cada 2h)
# ------------------------------------------------------------------
def task_sync_tracking():
    """Consulta rastreios no CJ e atualiza o ML automaticamente."""
    logger.info("[>] [Tarefa] Atualizando rastreios CJ→ML...")

    with SessionLocal() as db:
        manager = _get_order_manager(db)
        total = manager.sync_tracking_codes()
        logger.info(f"[OK] [Tarefa] {total} rastreios atualizados no ML")


# ------------------------------------------------------------------
# Tarefa 4: Relatorio diario (23:50)
# ------------------------------------------------------------------
def task_daily_report():
    logger.info("[>] [Tarefa] Gerando relatorio diario...")
    with SessionLocal() as db:
        analytics = AnalyticsEngine(db)
        report = analytics.generate_daily_report(date.today())
        notifier.notify_daily_report(report)
        logger.info(f"[OK] [Tarefa] Relatorio: R$ {report.total_profit:.2f} de lucro")


# ------------------------------------------------------------------
# Tarefa 5: Importar produtos (a cada 12h)
# Dropi -> ML (entrega rapida)
# AliExpress -> TikTok Shop + Shopify
# ------------------------------------------------------------------
def task_import_products(
    keywords: str = "bluetooth earphone,smartwatch,phone accessories,organizador casa",
    max_per_keyword: int = 3,
    platforms: list = None,
):
    logger.info("[>] [Tarefa] Importando novos produtos...")
    shopify, tiktok, ml, dropi, cj, pricing = _get_clients()
    pricing.refresh_exchange_rate()

    with SessionLocal() as db:
        imported = 0

        # --- Dropi + CJ -> Mercado Livre ---
        from suppliers.dropi_scraper import DropiWebScraper
        from agents.product_selector import ProductSelectorAgent
        agent = ProductSelectorAgent(pricing)
        candidates = []

        scraper = DropiWebScraper()
        if scraper._available:
            dropi_prods = scraper.get_products(max_products=30)
            candidates += [p for p in dropi_prods if p.category != "Roupas"]

        for kw in ["car phone holder", "pet hair glove", "led ring light", "cable clip", "mini fan"]:
            candidates += cj.search_products(keyword=kw, min_price_usd=2.0, max_price_usd=18.0, page_size=10)

        existing = {p[0] for p in db.query(Product.supplier_id).all()}
        selected = agent.run(candidates, max_products=max_per_keyword * 3, existing_ids=existing)

        for sp in selected:
            p = sp.product
            try:
                ml_id = ml.create_product(p, sp.selling_price)
                cost_usd = p.cost_price_usd if p.supplier == "cj_dropshipping" else 0
                cost_brl = sp.cost_brl
                db.add(Product(
                    supplier_id=p.supplier_id, supplier_url=p.supplier_url,
                    platform_id=ml_id, title=p.title, description=p.description,
                    category=p.category, image_url=p.image_url,
                    images=json.dumps(p.images),
                    cost_price_usd=cost_usd, cost_price_brl=cost_brl,
                    selling_price=sp.selling_price, shipping_cost_usd=p.shipping_cost_usd,
                    stock_quantity=p.stock_quantity, rating=p.rating,
                    orders_count=p.orders_count, supplier=p.supplier,
                    last_synced_at=datetime.utcnow(),
                ))
                db.flush()
                imported += 1
            except Exception as e:
                logger.error(f"[import] Falha '{p.title[:40]}': {e}")

        db.commit()
        logger.info(f"[OK] [Tarefa] {imported} produtos importados (Dropi+CJ->ML)")


# ------------------------------------------------------------------
# Tarefa 5b: Agente autonomo de selecao de produtos (a cada 8h)
# Coleta candidatos de todos os fornecedores, pontua por IA e publica
# os melhores automaticamente nas plataformas configuradas.
# ------------------------------------------------------------------
def task_auto_select_products(max_products: int = 5):
    logger.info("[>] [Agent] Iniciando selecao automatica de produtos...")
    from agents.product_selector import ProductSelectorAgent

    shopify, tiktok, ml, dropi, cj, pricing = _get_clients()
    agent = ProductSelectorAgent(pricing)

    with SessionLocal() as db:
        existing_ids = {p[0] for p in db.query(Product.supplier_id).all()}

        # --- Coletar candidatos ---
        candidates = []

        # Dropi: uma unica sessao de browser busca o catalogo completo
        try:
            from suppliers.dropi_scraper import DropiWebScraper
            scraper = DropiWebScraper()
            if scraper._available:
                dropi_products = scraper.get_products(max_products=40)
                # Filtra roupas: alto risco de devolucao por tamanho no ML
                dropi_products = [p for p in dropi_products if p.category != "Roupas"]
                candidates += dropi_products
                logger.info(f"[Agent] Dropi scraper: {len(dropi_products)} produtos (sem roupas)")
            else:
                logger.warning("[Agent] Dropi sem sessao — execute: python main.py dropi-setup")
        except Exception as e:
            logger.error(f"[Agent] Dropi scraper erro: {e}")

        # CJ Dropshipping: produtos LEVES de armazem China (frete ~USD 8, prazo ~20 dias)
        # Evitar itens pesados (mop, organizador grande) — frete inviavel da China
        cj_keywords = [
            "car phone holder magnetic",  # suporte celular carro
            "phone stand desk",           # suporte mesa celular
            "cable organizer clip",       # organizador cabos
            "pet hair removal glove",     # luva pelos pet
            "led ring light mini",        # ring light portatil
            "electric nail drill",        # manicure eletrica
            "face massage roller",        # rolo facial
            "mini fan portable",          # mini ventilador
        ]
        for kw in cj_keywords:
            found = cj.search_products(keyword=kw, min_price_usd=2.0, max_price_usd=18.0, page_size=8)
            candidates += found
            logger.info(f"[Agent] CJ '{kw}': {len(found)} produtos")

        if not candidates:
            logger.warning("[Agent] Nenhum candidato encontrado — verifique as conexoes com fornecedores")
            return

        # --- Agente seleciona os melhores ---
        selected = agent.run(candidates, max_products=max_products, existing_ids=existing_ids)

        if not selected:
            logger.info("[Agent] Nenhum produto passou pelos criterios de selecao neste ciclo")
            return

        # --- Publicar selecionados ---
        imported = 0
        for sp in selected:
            p = sp.product
            try:
                if p.supplier == "dropi":
                    platform_id = ml.create_product(p, sp.selling_price)
                    cost_usd = 0
                else:
                    # CJ e outros fornecedores -> ML tambem
                    platform_id = ml.create_product(p, sp.selling_price)
                    cost_usd = p.cost_price_usd

                new_product = Product(
                    supplier_id=p.supplier_id,
                    supplier_url=p.supplier_url,
                    platform_id=platform_id,
                    title=p.title,
                    description=p.description,
                    category=p.category,
                    image_url=p.image_url,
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
                )
                # Savepoint: falha neste produto nao desfaz os anteriores
                with db.begin_nested():
                    db.add(new_product)
                notifier.notify_new_product(new_product)
                imported += 1
                logger.info(f"[Agent] Publicado: {p.title[:55]} -> {platform_id}")
            except Exception as e:
                logger.error(f"[Agent] Falha ao publicar '{p.title[:40]}': {e}")

        db.commit()
        logger.info(f"[OK] [Agent] {imported}/{len(selected)} produtos publicados automaticamente")


# ------------------------------------------------------------------
# Tarefa 6: Atualizar cambio (a cada hora)
# ------------------------------------------------------------------
def task_update_exchange_rate():
    PricingEngine().refresh_exchange_rate()
    logger.info("[OK] [Tarefa] Cambio atualizado")


# ------------------------------------------------------------------
# Tarefa 7: Repricing automatico (diario 02:00)
# ------------------------------------------------------------------
def task_auto_reprice():
    logger.info("[>] [Tarefa] Repricing automatico...")
    shopify, tiktok, ml, _, _, pricing = _get_clients()

    with SessionLocal() as db:
        products = db.query(Product).filter(Product.status == ProductStatus.ACTIVE).all()
        repriced = 0
        for product in products:
            if not product.selling_price or not product.cost_price_brl:
                continue
            days = (datetime.utcnow() - product.updated_at).days if product.orders_count == 0 and product.updated_at else 0
            new_price, reason = pricing.suggest_reprice(
                product.selling_price, product.cost_price_brl, days, 0.02
            )
            if new_price != product.selling_price:
                old = product.selling_price
                product.selling_price = new_price
                _update_price_on_platform(shopify, tiktok, ml, product.platform_id, new_price)
                db.add(PriceHistory(product_id=product.id, old_price=old, new_price=new_price, reason=reason))
                notifier.notify_price_update(product.title, old, new_price, reason)
                repriced += 1
        db.commit()
        logger.info(f"[OK] [Tarefa] {repriced} produtos reprecificados")
