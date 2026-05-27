"""
Gerenciador de pedidos — ML + fulfillment automático no CJ.

Fluxo completo (sem intervenção humana):
  1. ML: detecta pedidos pagos (get_unfulfilled_orders)
  2. DB: localiza o produto e identifica o fornecedor
  3. CJ: faz o pedido automaticamente com endereço do cliente
  4. DB: salva CJ order ID
  5. CJ: quando despacha, retorna o código de rastreio
  6. ML: marca como enviado com o código de rastreio

Para produtos Dropi: tenta API interna capturada; fallback: alerta Telegram.
"""

import json
import logging
from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session

from database.models import Order, OrderStatus, Product

logger = logging.getLogger(__name__)


class OrderManager:
    def __init__(self, ml_client, cj_client, notifier, db: Session, dropi_client=None):
        self.ml = ml_client
        self.cj = cj_client
        self.dropi = dropi_client
        self.notifier = notifier
        self.db = db

    # ------------------------------------------------------------------
    # Captura e encaminhamento de pedidos
    # ------------------------------------------------------------------
    def process_new_orders(self) -> list[Order]:
        """
        Busca pedidos pagos no ML e encaminha automaticamente ao fornecedor.
        Retorna lista de ordens criadas neste ciclo.
        """
        raw_orders = self.ml.get_unfulfilled_orders()
        processed = []

        for raw in raw_orders:
            order_id = str(raw["id"])
            if self.db.query(Order).filter(Order.platform_order_id == order_id).first():
                continue  # já processado

            addr = raw.get("shipping_address", {})
            customer = raw.get("customer", {})

            for line_item in raw.get("line_items", []):
                product_id = str(line_item.get("product_id", ""))
                sku = line_item.get("sku", "")

                db_product = (
                    self.db.query(Product)
                    .filter(
                        (Product.platform_id == product_id) |
                        (Product.supplier_id == sku)
                    )
                    .first()
                )

                sale_price = float(line_item.get("price", 0)) * int(line_item.get("quantity", 1))
                cost_brl = db_product.cost_price_brl if db_product else sale_price * 0.45
                ml_fee = sale_price * 0.12        # comissão ML Clássico ~12%
                profit = sale_price - cost_brl - ml_fee

                order = Order(
                    platform_order_id=order_id,
                    product_id=db_product.id if db_product else None,
                    customer_name=(
                        f"{customer.get('first_name', '')} "
                        f"{customer.get('last_name', '')}".strip()
                        or addr.get("first_name", "") + " " + addr.get("last_name", "")
                    ).strip(),
                    customer_email=raw.get("email", ""),
                    shipping_address=json.dumps(addr, ensure_ascii=False),
                    quantity=int(line_item.get("quantity", 1)),
                    sale_price=sale_price,
                    cost_price=cost_brl,
                    platform_fee=ml_fee,
                    profit=profit,
                    status=OrderStatus.PENDING,
                )
                self.db.add(order)
                self.db.flush()

                supplier = db_product.supplier if db_product else "unknown"
                supplier_order_id = self._forward_to_supplier(order, raw, line_item, db_product, supplier)

                if supplier_order_id:
                    order.supplier_order_id = supplier_order_id
                    order.status = OrderStatus.FORWARDED
                    order.forwarded_at = datetime.utcnow()
                    logger.info(
                        f"[Orders] Pedido ML {order_id} → fornecedor {supplier}: "
                        f"{supplier_order_id}"
                    )
                else:
                    order.status = OrderStatus.PENDING
                    order.error_message = f"Falha ao encaminhar para {supplier}"

                if db_product:
                    db_product.orders_count = (db_product.orders_count or 0) + 1

                processed.append(order)

        self.db.commit()
        logger.info(f"[Orders] {len(processed)} pedidos processados")
        return processed

    def _forward_to_supplier(
        self, order, raw_order: dict, line_item: dict,
        db_product: Optional[Product], supplier: str,
    ) -> Optional[str]:
        addr = raw_order.get("shipping_address", {})
        customer_name = order.customer_name or addr.get("first_name", "Cliente")
        phone = addr.get("phone", "") or raw_order.get("customer", {}).get("phone", "")
        address1 = addr.get("address1", "")
        city = addr.get("city", "")
        province = addr.get("province", "")
        zip_code = addr.get("zip", "")
        quantity = order.quantity

        # --- CJ Dropshipping: pedido 100% automático via API ---
        if supplier == "cj_dropshipping" and db_product:
            return self.cj.place_order(
                ml_order_id=order.platform_order_id,
                supplier_id=db_product.supplier_id,
                quantity=quantity,
                customer_name=customer_name,
                customer_phone=phone,
                address=address1,
                city=city,
                province=province,
                zip_code=zip_code,
                country_code="BR",
                remark=f"ML order {order.platform_order_id}",
            )

        # --- Dropi: tenta API capturada; fallback: alerta Telegram ---
        if supplier == "dropi" and db_product:
            if self.dropi:
                dropi_id = self.dropi.place_order(
                    ml_order_id=order.platform_order_id,
                    supplier_id=db_product.supplier_id,
                    quantity=quantity,
                    customer_name=customer_name,
                    customer_phone=phone,
                    address=address1,
                    city=city,
                    province=province,
                    zip_code=zip_code,
                    country_code="BR",
                    remark=f"ML order {order.platform_order_id}",
                )
                if dropi_id:
                    return dropi_id
            # Fallback: alerta manual se API falhou ou não configurada
            self._alert_dropi_manual(order, addr, db_product)
            return f"DROPI-MANUAL-{order.platform_order_id}"

        # --- Fornecedor desconhecido ---
        logger.warning(f"[Orders] Fornecedor desconhecido: {supplier} | pedido {order.platform_order_id}")
        self._send_alert(
            f"⚠️ Pedido ML {order.platform_order_id} sem fulfillment automático "
            f"(fornecedor: {supplier}). Acesse o ML para processar manualmente."
        )
        return None

    def _alert_dropi_manual(self, order, addr: dict, db_product: Optional[Product]):
        """Notifica Telegram para o usuário fazer o pedido manualmente no Dropi."""
        product_title = db_product.title[:50] if db_product else "Produto Dropi"
        product_url = db_product.supplier_url if db_product else ""
        msg = (
            f"🛒 PEDIDO DROPI — AÇÃO NECESSÁRIA\n\n"
            f"Produto: {product_title}\n"
            f"URL Dropi: {product_url}\n\n"
            f"Entregar para:\n"
            f"  {order.customer_name}\n"
            f"  {addr.get('address1', '')}\n"
            f"  {addr.get('city', '')} - {addr.get('province', '')}\n"
            f"  CEP: {addr.get('zip', '')}\n"
            f"  Tel: {addr.get('phone', '')}\n\n"
            f"Pedido ML: {order.platform_order_id}\n"
            f"Valor: R$ {order.sale_price:.2f}"
        )
        self._send_alert(msg)
        logger.info(f"[Orders] Alerta Dropi enviado para pedido {order.platform_order_id}")

    def _send_alert(self, message: str):
        try:
            self.notifier.send(message)
        except Exception:
            logger.warning(f"[Orders] Falha ao enviar alerta: {message[:100]}")

    # ------------------------------------------------------------------
    # Sync de rastreios
    # ------------------------------------------------------------------
    def sync_tracking_codes(self) -> int:
        """
        Consulta rastreios nos fornecedores e atualiza o ML automaticamente.
        Retorna número de pedidos atualizados.
        """
        forwarded = (
            self.db.query(Order)
            .filter(Order.status == OrderStatus.FORWARDED)
            .filter(Order.supplier_order_id.isnot(None))
            .all()
        )

        updated = 0
        for order in forwarded:
            sid = order.supplier_order_id or ""

            # Ignora alertas manuais Dropi (não têm rastreio automático)
            if sid.startswith("DROPI-MANUAL-"):
                continue

            tracking = None
            if order.product and order.product.supplier == "cj_dropshipping":
                tracking = self.cj.get_order_tracking(sid)
            elif sid.startswith("CJ-"):
                tracking = self.cj.get_order_tracking(sid)
            elif self.dropi and order.product and order.product.supplier == "dropi":
                tracking = self.dropi.get_order_tracking(sid)

            if tracking and tracking.get("number"):
                order.tracking_code = tracking["number"]
                order.status = OrderStatus.SHIPPED
                order.shipped_at = datetime.utcnow()
                self.ml.mark_fulfilled(
                    order.platform_order_id,
                    tracking["number"],
                    tracking.get("company", "China Post"),
                )
                logger.info(
                    f"[Orders] Rastreio ML {order.platform_order_id}: "
                    f"{tracking['number']} ({tracking.get('company')})"
                )
                updated += 1

        self.db.commit()
        return updated

    def cancel_order(self, platform_order_id: str, reason: str = "customer_request") -> bool:
        order = self.db.query(Order).filter(Order.platform_order_id == platform_order_id).first()
        if not order:
            return False
        order.status = OrderStatus.CANCELLED
        order.error_message = reason
        self.db.commit()
        return True
