"""
Dashboard Web — FastAPI + Jinja2 + Bootstrap 5

Rotas:
  GET  /              → Dashboard principal (KPIs)
  GET  /products      → Lista de produtos
  GET  /orders        → Lista de pedidos
  GET  /analytics     → Gráficos e métricas avançadas
  POST /api/import    → Importar produtos manualmente
  POST /api/demo-order → Criar pedido de teste
  GET  /api/overview  → JSON com KPIs
  GET  /api/scheduler → Status das tarefas agendadas
"""

import json
import logging

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from analytics.reports import AnalyticsEngine
from automation.tasks import task_import_products, task_process_orders, task_sync_products
from config import settings
from database.connection import get_db
from database.models import Order, OrderStatus, Product, ProductStatus
from platforms.shopify_client import ShopifyClient
from platforms.tiktok_shop import TikTokShopClient
from platforms.mercadolivre import MercadoLivreClient

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    app = FastAPI(title="Dropship Automation", version="1.0.0", docs_url="/docs")

    import os
    static_path = os.path.join(os.path.dirname(__file__), "static")
    templates_path = os.path.join(os.path.dirname(__file__), "templates")

    app.mount("/static", StaticFiles(directory=static_path), name="static")
    templates = Jinja2Templates(directory=templates_path)

    shopify = ShopifyClient(settings.shopify_shop_url, settings.shopify_access_token)
    tiktok = TikTokShopClient(
        settings.tiktok_app_key, settings.tiktok_app_secret,
        settings.tiktok_access_token, settings.tiktok_shop_id,
    )
    ml = MercadoLivreClient(
        settings.ml_client_id, settings.ml_client_secret,
        settings.ml_access_token, settings.ml_refresh_token,
    )

    # Plataform status helper passado para templates
    def _platform_status() -> dict:
        return {
            "ml": settings.ml_configured,
            "dropi": bool(settings.dropi_api_token),
            "tiktok": settings.tiktok_configured,
            "telegram": settings.telegram_configured,
            "aliexpress": settings.aliexpress_configured,
            "dsers": bool(settings.dsers_api_token),
            "shopify": settings.shopify_configured,
        }

    # ------------------------------------------------------------------
    # Helpers de template
    # ------------------------------------------------------------------
    def format_brl(value: float) -> str:
        return f"R$ {value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

    templates.env.filters["brl"] = format_brl

    # ------------------------------------------------------------------
    # Páginas HTML
    # ------------------------------------------------------------------
    @app.get("/", response_class=HTMLResponse)
    async def index(request: Request, db: Session = Depends(get_db)):
        analytics = AnalyticsEngine(db)
        overview = analytics.get_overview()
        top_products = analytics.get_top_products(5)
        daily_series = analytics.get_daily_series(14)
        orders_funnel = analytics.get_orders_funnel()

        recent_orders = (
            db.query(Order)
            .order_by(Order.created_at.desc())
            .limit(5)
            .all()
        )

        return templates.TemplateResponse("index.html", {
            "request": request,
            "overview": overview,
            "top_products": top_products,
            "daily_series": json.dumps(daily_series),
            "orders_funnel": json.dumps(orders_funnel),
            "recent_orders": recent_orders,
            "settings": settings,
            "page": "dashboard",
        })

    @app.get("/products", response_class=HTMLResponse)
    async def products_page(
        request: Request,
        db: Session = Depends(get_db),
        status: str = "all",
        page: int = 1,
        per_page: int = 20,
    ):
        query = db.query(Product)
        if status != "all":
            query = query.filter(Product.status == status)
        total = query.count()
        products = query.order_by(Product.created_at.desc()).offset((page - 1) * per_page).limit(per_page).all()

        return templates.TemplateResponse("products.html", {
            "request": request,
            "products": products,
            "total": total,
            "page": page,
            "per_page": per_page,
            "total_pages": (total + per_page - 1) // per_page,
            "status_filter": status,
            "page_name": "products",
            "settings": settings,
        })

    @app.get("/orders", response_class=HTMLResponse)
    async def orders_page(
        request: Request,
        db: Session = Depends(get_db),
        status: str = "all",
        page: int = 1,
        per_page: int = 20,
    ):
        query = db.query(Order)
        if status != "all":
            query = query.filter(Order.status == status)
        total = query.count()
        orders = query.order_by(Order.created_at.desc()).offset((page - 1) * per_page).limit(per_page).all()

        return templates.TemplateResponse("orders.html", {
            "request": request,
            "orders": orders,
            "total": total,
            "page": page,
            "per_page": per_page,
            "total_pages": (total + per_page - 1) // per_page,
            "status_filter": status,
            "order_statuses": [s.value for s in OrderStatus],
            "page_name": "orders",
            "settings": settings,
        })

    @app.get("/onboarding", response_class=HTMLResponse)
    async def onboarding_page(request: Request):
        return templates.TemplateResponse("onboarding.html", {
            "request": request,
            "settings": settings,
            "platforms": _platform_status(),
            "page_name": "onboarding",
        })

    # OAuth Mercado Livre — usa httpbin como redirect para contornar exigência de HTTPS
    ML_REDIRECT_URI = "https://httpbin.org/anything"

    @app.get("/auth/ml")
    async def ml_auth_start():
        url = ml.get_auth_url(ML_REDIRECT_URI)
        return RedirectResponse(url)

    @app.get("/auth/ml/callback")
    async def ml_auth_callback(code: str):
        data = ml.exchange_code(code, ML_REDIRECT_URI)
        _save_ml_tokens(data.get("access_token", ""), data.get("refresh_token", ""))
        return RedirectResponse("/onboarding?ml_auth=success")

    @app.post("/auth/ml/manual")
    async def ml_auth_manual(code: str = Form(...)):
        """Rota para colar o código manualmente copiado da URL do httpbin."""
        try:
            data = ml.exchange_code(code, ML_REDIRECT_URI)
            _save_ml_tokens(data.get("access_token", ""), data.get("refresh_token", ""))
            return {"status": "ok", "message": "Mercado Livre conectado com sucesso!"}
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Código inválido ou expirado: {e}")

    @app.get("/setup", response_class=HTMLResponse)
    async def setup_page(request: Request):
        return templates.TemplateResponse("setup.html", {
            "request": request,
            "settings": settings,
            "page_name": "setup",
        })

    @app.get("/plano", response_class=HTMLResponse)
    async def plano_page(request: Request):
        import markdown
        from pathlib import Path
        md_path = Path("PLANO_DROPSHIP.md")
        content = md_path.read_text(encoding="utf-8") if md_path.exists() else "# Plano não encontrado"
        html_content = markdown.markdown(content, extensions=["tables", "fenced_code"])
        return templates.TemplateResponse("plano.html", {
            "request": request,
            "content": html_content,
            "page_name": "plano",
            "settings": settings,
        })

    @app.get("/analytics", response_class=HTMLResponse)
    async def analytics_page(request: Request, db: Session = Depends(get_db)):
        analytics = AnalyticsEngine(db)
        overview = analytics.get_overview()
        daily_series = analytics.get_daily_series(30)
        top_products = analytics.get_top_products(10)
        orders_funnel = analytics.get_orders_funnel()

        return templates.TemplateResponse("analytics.html", {
            "request": request,
            "overview": overview,
            "daily_series": json.dumps(daily_series),
            "top_products": top_products,
            "orders_funnel": json.dumps(orders_funnel),
            "page_name": "analytics",
            "settings": settings,
        })

    # ------------------------------------------------------------------
    # API JSON
    # ------------------------------------------------------------------
    @app.get("/api/overview")
    async def api_overview(db: Session = Depends(get_db)):
        analytics = AnalyticsEngine(db)
        return analytics.get_overview()

    @app.get("/api/scheduler")
    async def api_scheduler_status():
        from automation.scheduler import get_scheduler
        sched = get_scheduler()
        if not sched:
            return {"running": False, "jobs": []}
        jobs = []
        for job in sched.get_jobs():
            jobs.append({
                "id": job.id,
                "name": job.name,
                "next_run": str(job.next_run_time) if job.next_run_time else None,
            })
        return {"running": sched.running, "jobs": jobs}

    @app.post("/api/import")
    async def api_import_products(
        keywords: str = Form(default="bluetooth earphone,smartwatch"),
        max_per_keyword: int = Form(default=3),
    ):
        try:
            task_import_products(keywords=keywords, max_per_keyword=max_per_keyword)
            return {"status": "ok", "message": "Importação concluída"}
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    @app.post("/api/agent/run")
    async def api_agent_run(max_products: int = Form(default=5)):
        """Dispara o agente de selecao automatica de produtos imediatamente."""
        import threading
        from automation.tasks import task_auto_select_products
        t = threading.Thread(target=task_auto_select_products, kwargs={"max_products": max_products}, daemon=True)
        t.start()
        return {"status": "ok", "message": f"Agente iniciado — selecionando ate {max_products} produtos em background"}

    @app.post("/api/sync-products")
    async def api_sync_products():
        try:
            task_sync_products()
            return {"status": "ok", "message": "Sincronização concluída"}
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    @app.post("/api/process-orders")
    async def api_process_orders():
        try:
            task_process_orders()
            return {"status": "ok", "message": "Pedidos processados"}
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    @app.post("/api/demo-order")
    async def api_demo_order(
        platform: str = Form(default="tiktok"),
        db: Session = Depends(get_db),
    ):
        """Cria um pedido de demo no Shopify ou TikTok Shop para testar o fluxo completo."""
        product = db.query(Product).filter(Product.status == ProductStatus.ACTIVE).first()
        if not product:
            raise HTTPException(status_code=404, detail="Nenhum produto ativo. Importe produtos primeiro.")

        if platform == "tiktok":
            raw_order = tiktok.add_demo_order(
                product.platform_id or "DEMO",
                product.title,
                product.selling_price or 99.90,
            )
        else:
            raw_order = shopify.add_demo_order(
                product.platform_id or "DEMO",
                product.title,
                product.selling_price or 99.90,
            )

        task_process_orders()
        return {
            "status": "ok",
            "order_id": raw_order["id"],
            "platform": platform,
            "message": f"Pedido demo criado no {platform.title()} e processado",
        }

    @app.delete("/api/products/{product_id}")
    async def api_delete_product(product_id: int, db: Session = Depends(get_db)):
        product = db.query(Product).filter(Product.id == product_id).first()
        if not product:
            raise HTTPException(status_code=404, detail="Produto não encontrado")
        product.status = ProductStatus.REMOVED
        if product.platform_id:
            shopify.archive_product(product.platform_id)
        db.commit()
        return {"status": "ok"}

    return app


def _save_ml_tokens(access_token: str, refresh_token: str) -> None:
    """Persiste os tokens do ML no arquivo .env para reuso entre reinicializacoes."""
    import os
    env_path = ".env"
    if not os.path.exists(env_path):
        return
    with open(env_path, "r", encoding="utf-8") as f:
        content = f.read()

    def _replace_or_append(text: str, key: str, value: str) -> str:
        import re
        pattern = rf"^{key}=.*$"
        replacement = f"{key}={value}"
        if re.search(pattern, text, re.MULTILINE):
            return re.sub(pattern, replacement, text, flags=re.MULTILINE)
        return text + f"\n{replacement}"

    content = _replace_or_append(content, "ML_ACCESS_TOKEN", access_token)
    content = _replace_or_append(content, "ML_REFRESH_TOKEN", refresh_token)

    with open(env_path, "w", encoding="utf-8") as f:
        f.write(content)

    # Atualiza settings em runtime tambem
    settings.ml_access_token = access_token
    settings.ml_refresh_token = refresh_token
    logger.info("ML tokens salvos no .env")
