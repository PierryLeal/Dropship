# -*- coding: utf-8 -*-
"""
Dropship Automation - Entry Point

Execucao:
  python main.py             -> Inicia dashboard + scheduler
  python main.py import      -> Importa produtos imediatamente
  python main.py orders      -> Processa pedidos agora
  python main.py report      -> Gera relatorio do dia
  python main.py demo        -> Executa fluxo demo completo
"""

import io
import logging
import re
import sys
import uvicorn
from pathlib import Path

# Garante UTF-8 no stdout em Windows
if sys.stdout.encoding != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

from database.connection import init_db
from config import settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)


def print_banner():
    print()
    print("=" * 45)
    print("     DROPSHIP AUTOMATION")
    print("     Sistema de Vendas 100% Automatizado")
    print("=" * 45)
    print()


def check_config():
    warnings = []
    if not settings.shopify_configured:
        warnings.append("[!] Shopify nao configurado (SHOPIFY_SHOP_URL / SHOPIFY_ACCESS_TOKEN)")
    if not settings.aliexpress_configured:
        warnings.append("[!] AliExpress nao configurado (ALIEXPRESS_APP_KEY / ALIEXPRESS_APP_SECRET)")
    if not settings.telegram_configured:
        warnings.append("[!] Telegram nao configurado - notificacoes desabilitadas")

    if warnings:
        print("Modo DEMO ativado para modulos nao configurados:")
        for w in warnings:
            print(f"   {w}")
        print("   Configure as credenciais no arquivo .env\n")
    else:
        print("[OK] Todas as integracoes configuradas!\n")


def run_server():
    from automation.scheduler import start_scheduler
    from notifications.telegram import TelegramNotifier
    from dashboard.app import create_app

    print_banner()
    check_config()

    logger.info("Inicializando banco de dados...")
    init_db()

    logger.info("Iniciando scheduler de automacao...")
    start_scheduler()

    notifier = TelegramNotifier()
    notifier.notify_startup()

    app = create_app()

    print("=" * 50)
    print("  Dashboard: http://localhost:8000")
    print("  API Docs:  http://localhost:8000/docs")
    print("=" * 50)
    print()

    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="warning")


def run_import():
    from automation.tasks import task_import_products
    init_db()
    print_banner()
    print("Importando produtos do AliExpress...")
    task_import_products()
    print("[OK] Importacao concluida!")


def run_orders():
    from automation.tasks import task_process_orders
    init_db()
    print_banner()
    print("Processando pedidos pendentes...")
    task_process_orders()
    print("[OK] Processamento concluido!")


def run_report():
    from automation.tasks import task_daily_report
    init_db()
    print_banner()
    print("Gerando relatorio diario...")
    task_daily_report()
    print("[OK] Relatorio gerado e enviado!")


def run_demo():
    """Executa o fluxo completo de demonstracao."""
    init_db()
    print_banner()
    print("Iniciando demo completo...\n")

    from automation.tasks import task_import_products, task_process_orders
    from database.connection import SessionLocal
    from database.models import Product, ProductStatus
    from platforms.shopify_client import ShopifyClient

    print("1. Importando produtos do AliExpress (modo demo)...")
    task_import_products(keywords="bluetooth earphone", max_per_keyword=2)

    with SessionLocal() as db:
        products = db.query(Product).filter(Product.status == ProductStatus.ACTIVE).limit(2).all()
        print(f"   -> {len(products)} produtos importados\n")

        shopify = ShopifyClient(settings.shopify_shop_url, settings.shopify_access_token)
        for p in products:
            shopify.add_demo_order(p.platform_id or "DEMO", p.title, p.selling_price or 99.90)
            print(f"2. Pedido demo criado para: {p.title[:50]}")

    print("\n3. Processando pedidos...")
    task_process_orders()

    print("\n[OK] Demo concluido!")
    print("     Inicie o servidor com: python main.py")
    print("     Acesse: http://localhost:8000\n")


def run_dropi_setup():
    """Abre browser para login no Dropi e salva sessao para automacao."""
    from suppliers.dropi_scraper import DropiWebScraper
    DropiWebScraper.setup_session()


def run_telegram_setup():
    """Guia interativo para configurar notificacoes do Telegram."""
    print()
    print("=" * 55)
    print("  SETUP TELEGRAM — Notificacoes em tempo real")
    print("=" * 55)
    print()
    print("Passo 1: Crie seu bot")
    print("  1. Abra o Telegram e procure por @BotFather")
    print("  2. Envie /newbot")
    print("  3. Escolha um nome (ex: Dropship Bot)")
    print("  4. Escolha um username (ex: meu_dropship_bot)")
    print("  5. Copie o TOKEN que o BotFather enviar")
    print()
    token = input("Cole o TOKEN do bot aqui: ").strip()
    if not token or ":" not in token:
        print("[ERRO] Token invalido. Deve ter formato: 123456789:ABCDEF...")
        return

    print()
    print("Passo 2: Obter seu Chat ID")
    print(f"  1. Abra o Telegram e envie qualquer mensagem para o seu bot")
    print(f"  2. Acesse no browser:")
    print(f"     https://api.telegram.org/bot{token}/getUpdates")
    print(f"  3. Procure por 'chat' -> 'id' no JSON")
    print()
    chat_id = input("Cole o CHAT ID aqui: ").strip()
    if not chat_id:
        print("[ERRO] Chat ID invalido.")
        return

    # Testa o bot antes de salvar
    import requests
    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": "Dropship conectado! Notificacoes ativas.", "parse_mode": "HTML"},
            timeout=10,
        )
        resp.raise_for_status()
        print()
        print("[OK] Mensagem de teste enviada com sucesso!")
    except Exception as e:
        print(f"\n[ERRO] Nao foi possivel enviar mensagem: {e}")
        print("       Verifique o token e o chat_id e tente novamente.")
        return

    # Atualiza .env
    env_path = Path(".env")
    if env_path.exists():
        content = env_path.read_text(encoding="utf-8")
        content = content.replace(
            f"TELEGRAM_BOT_TOKEN=123456789:ABCDEFabcdef", f"TELEGRAM_BOT_TOKEN={token}"
        )
        content = content.replace(
            "TELEGRAM_CHAT_ID=seu_chat_id", f"TELEGRAM_CHAT_ID={chat_id}"
        )
        # Caso ja tenha outro valor
        import re as _re
        content = _re.sub(r"TELEGRAM_BOT_TOKEN=.*", f"TELEGRAM_BOT_TOKEN={token}", content)
        content = _re.sub(r"TELEGRAM_CHAT_ID=.*", f"TELEGRAM_CHAT_ID={chat_id}", content)
        env_path.write_text(content, encoding="utf-8")
        print(f"[OK] Credenciais salvas em .env")
    else:
        print(f"[AVISO] Arquivo .env nao encontrado. Adicione manualmente:")
        print(f"        TELEGRAM_BOT_TOKEN={token}")
        print(f"        TELEGRAM_CHAT_ID={chat_id}")

    print()
    print("Pronto! Reinicie o servidor para ativar as notificacoes.")


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "server"
    commands = {
        "server": run_server,
        "import": run_import,
        "orders": run_orders,
        "report": run_report,
        "demo": run_demo,
        "dropi-setup": run_dropi_setup,
        "telegram-setup": run_telegram_setup,
    }
    func = commands.get(command)
    if not func:
        print(f"Comando invalido: {command}")
        print(f"Comandos disponiveis: {', '.join(commands.keys())}")
        sys.exit(1)
    func()
