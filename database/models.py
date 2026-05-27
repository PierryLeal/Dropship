import enum
from datetime import datetime
from sqlalchemy import (
    Column, Integer, String, Float, DateTime,
    Text, ForeignKey, Enum as SAEnum
)
from sqlalchemy.orm import relationship, declarative_base

Base = declarative_base()


class ProductStatus(str, enum.Enum):
    ACTIVE = "active"
    PAUSED = "paused"
    SOLD_OUT = "sold_out"
    REMOVED = "removed"


class OrderStatus(str, enum.Enum):
    PENDING = "pending"
    FORWARDED = "forwarded"
    CONFIRMED = "confirmed"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"
    REFUNDED = "refunded"


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True)
    supplier_id = Column(String, unique=True, index=True)   # AliExpress product ID
    supplier_url = Column(String)
    platform_id = Column(String, index=True)                # Shopify product ID

    title = Column(String, nullable=False)
    description = Column(Text)
    category = Column(String)
    image_url = Column(String)
    images = Column(Text)                                   # JSON array

    cost_price_usd = Column(Float)
    cost_price_brl = Column(Float)
    selling_price = Column(Float)                           # Final BRL price
    shipping_cost_usd = Column(Float, default=0.0)

    stock_quantity = Column(Integer, default=999)
    status = Column(String, default=ProductStatus.ACTIVE)
    supplier = Column(String, default="aliexpress")

    orders_count = Column(Integer, default=0)
    rating = Column(Float, default=0.0)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    last_synced_at = Column(DateTime)

    orders = relationship("Order", back_populates="product")
    price_history = relationship("PriceHistory", back_populates="product")


class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True)
    platform_order_id = Column(String, unique=True, index=True)  # Shopify order ID
    supplier_order_id = Column(String, index=True)               # AliExpress order ID

    product_id = Column(Integer, ForeignKey("products.id"))
    product = relationship("Product", back_populates="orders")

    customer_name = Column(String)
    customer_email = Column(String)
    shipping_address = Column(Text)                 # JSON string

    quantity = Column(Integer, default=1)
    sale_price = Column(Float)                      # Price customer paid (BRL)
    cost_price = Column(Float)                      # Supplier cost (BRL)
    shipping_cost = Column(Float, default=0.0)
    platform_fee = Column(Float, default=0.0)       # Shopify fee ~2%
    profit = Column(Float, default=0.0)             # Net profit

    status = Column(String, default=OrderStatus.PENDING)
    tracking_code = Column(String)
    error_message = Column(Text)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    forwarded_at = Column(DateTime)
    shipped_at = Column(DateTime)
    delivered_at = Column(DateTime)


class PriceHistory(Base):
    __tablename__ = "price_history"

    id = Column(Integer, primary_key=True)
    product_id = Column(Integer, ForeignKey("products.id"))
    product = relationship("Product", back_populates="price_history")

    old_price = Column(Float)
    new_price = Column(Float)
    reason = Column(String)
    created_at = Column(DateTime, default=datetime.utcnow)


class DailyReport(Base):
    __tablename__ = "daily_reports"

    id = Column(Integer, primary_key=True)
    date = Column(String, unique=True)              # YYYY-MM-DD

    total_orders = Column(Integer, default=0)
    total_revenue = Column(Float, default=0.0)
    total_cost = Column(Float, default=0.0)
    total_profit = Column(Float, default=0.0)
    profit_margin = Column(Float, default=0.0)      # %
    new_products = Column(Integer, default=0)

    created_at = Column(DateTime, default=datetime.utcnow)
