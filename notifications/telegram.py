"""
Notificações via Telegram Bot API.
Configure em: t.me/BotFather → crie um bot → copie o token.
Para obter seu chat_id: envie mensagem para seu bot e acesse:
  https://api.telegram.org/bot<TOKEN>/getUpdates
"""

import logging
from datetime import datetime

import requests

from config import settings

logger = logging.getLogger(__name__)


class TelegramNotifier:
    API_URL = "https://api.telegram.org/bot{token}/sendMessage"

    def __init__(self):
        self.token = settings.telegram_bot_token
        self.chat_id = settings.telegram_chat_id
        self._enabled = settings.telegram_configured

    def _send(self, text: str, parse_mode: str = "HTML") -> bool:
        if not self._enabled:
            logger.debug(f"[TELEGRAM DESABILITADO] {text[:80]}")
            return False
        try:
            resp = requests.post(
                self.API_URL.format(token=self.token),
                json={"chat_id": self.chat_id, "text": text, "parse_mode": parse_mode},
                timeout=10,
            )
            resp.raise_for_status()
            return True
        except Exception as e:
            logger.error(f"Erro ao enviar Telegram: {e}")
            return False

    def send(self, message: str) -> bool:
        """Envia mensagem livre (usada pelo OrderManager para alertas Dropi)."""
        return self._send(message, parse_mode="")

    # ------------------------------------------------------------------
    # Notificações estruturadas
    # ------------------------------------------------------------------
    def notify_new_order(self, order) -> bool:
        msg = (
            f"🛒 <b>Novo Pedido!</b>\n"
            f"━━━━━━━━━━━━━━━━━\n"
            f"📦 Pedido: <code>#{order.platform_order_id}</code>\n"
            f"👤 Cliente: {order.customer_name}\n"
            f"💰 Venda: R$ {order.sale_price:.2f}\n"
            f"📈 Lucro: R$ {order.profit:.2f}\n"
            f"🏭 Fornecedor: {order.supplier_order_id or 'Pendente'}\n"
            f"🕐 {datetime.now().strftime('%d/%m/%Y %H:%M')}"
        )
        return self._send(msg)

    def notify_order_shipped(self, order) -> bool:
        msg = (
            f"🚚 <b>Pedido Enviado!</b>\n"
            f"━━━━━━━━━━━━━━━━━\n"
            f"📦 Pedido: <code>#{order.platform_order_id}</code>\n"
            f"👤 Cliente: {order.customer_name}\n"
            f"📬 Rastreio: <code>{order.tracking_code}</code>\n"
            f"🕐 {datetime.now().strftime('%d/%m/%Y %H:%M')}"
        )
        return self._send(msg)

    def notify_new_product(self, product) -> bool:
        msg = (
            f"✅ <b>Produto Publicado!</b>\n"
            f"━━━━━━━━━━━━━━━━━\n"
            f"🏷️ {product.title[:60]}\n"
            f"💲 Custo: R$ {product.cost_price_brl:.2f}\n"
            f"💰 Preço: R$ {product.selling_price:.2f}\n"
            f"📈 Margem: {((product.selling_price - product.cost_price_brl) / product.selling_price * 100):.0f}%\n"
            f"🕐 {datetime.now().strftime('%d/%m/%Y %H:%M')}"
        )
        return self._send(msg)

    def notify_daily_report(self, report) -> bool:
        emoji_trend = "📈" if report.total_profit > 0 else "📉"
        msg = (
            f"{emoji_trend} <b>Relatório Diário — {report.date}</b>\n"
            f"━━━━━━━━━━━━━━━━━\n"
            f"🛒 Pedidos: {report.total_orders}\n"
            f"💵 Receita: R$ {report.total_revenue:.2f}\n"
            f"💸 Custos: R$ {report.total_cost:.2f}\n"
            f"💰 Lucro: R$ {report.total_profit:.2f}\n"
            f"📊 Margem: {report.profit_margin:.1f}%\n"
            f"🆕 Novos produtos: {report.new_products}"
        )
        return self._send(msg)

    def notify_error(self, context: str, error: str) -> bool:
        msg = (
            f"❌ <b>Erro no Sistema</b>\n"
            f"━━━━━━━━━━━━━━━━━\n"
            f"📌 Contexto: {context}\n"
            f"⚠️ Erro: {error[:200]}\n"
            f"🕐 {datetime.now().strftime('%d/%m/%Y %H:%M')}"
        )
        return self._send(msg)

    def notify_price_update(self, product_title: str, old_price: float, new_price: float, reason: str) -> bool:
        diff_pct = ((new_price - old_price) / old_price) * 100
        arrow = "⬆️" if new_price > old_price else "⬇️"
        msg = (
            f"{arrow} <b>Preço Atualizado</b>\n"
            f"━━━━━━━━━━━━━━━━━\n"
            f"🏷️ {product_title[:50]}\n"
            f"💰 R$ {old_price:.2f} → R$ {new_price:.2f} ({diff_pct:+.1f}%)\n"
            f"📝 {reason}"
        )
        return self._send(msg)

    def notify_startup(self) -> bool:
        msg = (
            f"🚀 <b>Sistema Dropship Iniciado!</b>\n"
            f"━━━━━━━━━━━━━━━━━\n"
            f"✅ Todos os módulos carregados\n"
            f"⏰ Automação ativa\n"
            f"🕐 {datetime.now().strftime('%d/%m/%Y %H:%M')}"
        )
        return self._send(msg)
