"""
Motor de analytics: gera métricas de negócio a partir do banco de dados.
"""

import logging
from datetime import date, datetime, timedelta
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from database.models import DailyReport, Order, OrderStatus, Product, ProductStatus

logger = logging.getLogger(__name__)


class AnalyticsEngine:
    def __init__(self, db: Session):
        self.db = db

    # ------------------------------------------------------------------
    # Resumo geral (KPIs do dashboard)
    # ------------------------------------------------------------------
    def get_overview(self) -> dict:
        today = date.today()
        month_start = today.replace(day=1)

        # Totais históricos
        all_orders = self.db.query(Order).all()
        total_revenue = sum(o.sale_price for o in all_orders if o.sale_price)
        total_profit = sum(o.profit for o in all_orders if o.profit)
        total_orders = len(all_orders)

        # Este mês
        month_orders = [o for o in all_orders if o.created_at and o.created_at.date() >= month_start]
        month_revenue = sum(o.sale_price for o in month_orders if o.sale_price)
        month_profit = sum(o.profit for o in month_orders if o.profit)

        # Hoje
        today_orders = [o for o in all_orders if o.created_at and o.created_at.date() == today]
        today_revenue = sum(o.sale_price for o in today_orders if o.sale_price)
        today_profit = sum(o.profit for o in today_orders if o.profit)

        # Produtos
        total_products = self.db.query(Product).filter(Product.status == ProductStatus.ACTIVE).count()

        return {
            "today": {
                "orders": len(today_orders),
                "revenue": round(today_revenue, 2),
                "profit": round(today_profit, 2),
            },
            "month": {
                "orders": len(month_orders),
                "revenue": round(month_revenue, 2),
                "profit": round(month_profit, 2),
                "margin": round((month_profit / month_revenue * 100) if month_revenue else 0, 1),
            },
            "all_time": {
                "orders": total_orders,
                "revenue": round(total_revenue, 2),
                "profit": round(total_profit, 2),
                "margin": round((total_profit / total_revenue * 100) if total_revenue else 0, 1),
            },
            "active_products": total_products,
        }

    # ------------------------------------------------------------------
    # Série temporal (últimos N dias)
    # ------------------------------------------------------------------
    def get_daily_series(self, days: int = 30) -> list[dict]:
        start = date.today() - timedelta(days=days - 1)
        series = []
        for i in range(days):
            d = start + timedelta(days=i)
            orders = (
                self.db.query(Order)
                .filter(func.date(Order.created_at) == d)
                .all()
            )
            revenue = sum(o.sale_price for o in orders if o.sale_price)
            profit = sum(o.profit for o in orders if o.profit)
            series.append({
                "date": d.isoformat(),
                "orders": len(orders),
                "revenue": round(revenue, 2),
                "profit": round(profit, 2),
            })
        return series

    # ------------------------------------------------------------------
    # Top produtos
    # ------------------------------------------------------------------
    def get_top_products(self, limit: int = 10) -> list[dict]:
        products = self.db.query(Product).filter(Product.orders_count > 0).order_by(Product.orders_count.desc()).limit(limit).all()
        result = []
        for p in products:
            orders = self.db.query(Order).filter(Order.product_id == p.id).all()
            total_revenue = sum(o.sale_price for o in orders if o.sale_price)
            total_profit = sum(o.profit for o in orders if o.profit)
            margin = (total_profit / total_revenue * 100) if total_revenue else 0
            result.append({
                "id": p.id,
                "title": p.title,
                "selling_price": p.selling_price,
                "orders_count": p.orders_count,
                "revenue": round(total_revenue, 2),
                "profit": round(total_profit, 2),
                "margin": round(margin, 1),
            })
        return result

    # ------------------------------------------------------------------
    # Relatório diário (para salvar no banco e enviar por Telegram)
    # ------------------------------------------------------------------
    def generate_daily_report(self, target_date: Optional[date] = None) -> DailyReport:
        d = target_date or date.today()
        date_str = d.isoformat()

        existing = self.db.query(DailyReport).filter(DailyReport.date == date_str).first()
        if existing:
            self.db.delete(existing)

        orders = (
            self.db.query(Order)
            .filter(func.date(Order.created_at) == d)
            .all()
        )
        products_created = (
            self.db.query(Product)
            .filter(func.date(Product.created_at) == d)
            .count()
        )

        revenue = sum(o.sale_price for o in orders if o.sale_price)
        cost = sum(o.cost_price for o in orders if o.cost_price)
        profit = sum(o.profit for o in orders if o.profit)
        margin = (profit / revenue * 100) if revenue else 0

        report = DailyReport(
            date=date_str,
            total_orders=len(orders),
            total_revenue=round(revenue, 2),
            total_cost=round(cost, 2),
            total_profit=round(profit, 2),
            profit_margin=round(margin, 1),
            new_products=products_created,
        )
        self.db.add(report)
        self.db.commit()
        self.db.refresh(report)
        return report

    # ------------------------------------------------------------------
    # Status de pedidos (funil)
    # ------------------------------------------------------------------
    def get_orders_funnel(self) -> dict:
        statuses = [s.value for s in OrderStatus]
        result = {}
        for status in statuses:
            count = self.db.query(Order).filter(Order.status == status).count()
            result[status] = count
        return result
