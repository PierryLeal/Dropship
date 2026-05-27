"""
Configuração do APScheduler.

Tarefas e intervalos:
  - Câmbio            : a cada 1h
  - Importar produtos : a cada 12h
  - Sincronizar produtos: a cada 6h
  - Processar pedidos : a cada 30min
  - Atualizar rastreios: a cada 2h
  - Repricing         : diário às 02:00
  - Relatório diário  : diário às 23:50
"""

import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from config import settings

logger = logging.getLogger(__name__)

_scheduler: BackgroundScheduler | None = None


def start_scheduler() -> BackgroundScheduler:
    global _scheduler

    from automation.tasks import (
        task_daily_report,
        task_import_products,
        task_process_orders,
        task_sync_products,
        task_sync_tracking,
        task_update_exchange_rate,
        task_auto_reprice,
        task_auto_select_products,
    )

    _scheduler = BackgroundScheduler(
        job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 300}
    )

    # Câmbio - a cada hora
    _scheduler.add_job(
        task_update_exchange_rate,
        IntervalTrigger(hours=1),
        id="exchange_rate",
        name="Atualizar câmbio USD/BRL",
        replace_existing=True,
    )

    # Importar produtos - a cada 12h
    _scheduler.add_job(
        task_import_products,
        IntervalTrigger(hours=12),
        id="import_products",
        name="Importar novos produtos do AliExpress",
        replace_existing=True,
    )

    # Sincronizar preços/estoque - a cada 6h
    _scheduler.add_job(
        task_sync_products,
        IntervalTrigger(seconds=settings.product_sync_interval),
        id="sync_products",
        name="Sincronizar produtos com fornecedor",
        replace_existing=True,
    )

    # Processar pedidos - a cada 30min
    _scheduler.add_job(
        task_process_orders,
        IntervalTrigger(seconds=settings.order_check_interval),
        id="process_orders",
        name="Processar novos pedidos",
        replace_existing=True,
    )

    # Atualizar rastreios - a cada 2h
    _scheduler.add_job(
        task_sync_tracking,
        IntervalTrigger(hours=2),
        id="sync_tracking",
        name="Atualizar códigos de rastreio",
        replace_existing=True,
    )

    # Repricing automático - diário às 02:00
    _scheduler.add_job(
        task_auto_reprice,
        CronTrigger(hour=2, minute=0),
        id="auto_reprice",
        name="Repricing automático",
        replace_existing=True,
    )

    # Agente de selecao automatica - a cada 8h
    _scheduler.add_job(
        task_auto_select_products,
        IntervalTrigger(hours=8),
        id="auto_select_products",
        name="Agente: selecao automatica de produtos",
        replace_existing=True,
    )

    # Relatório diário - às 23:50
    _scheduler.add_job(
        task_daily_report,
        CronTrigger(hour=23, minute=50),
        id="daily_report",
        name="Relatório diário",
        replace_existing=True,
    )

    _scheduler.start()
    logger.info("✅ Scheduler iniciado com %d tarefas", len(_scheduler.get_jobs()))
    return _scheduler


def stop_scheduler():
    global _scheduler
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
        logger.info("Scheduler encerrado")


def get_scheduler() -> BackgroundScheduler | None:
    return _scheduler
