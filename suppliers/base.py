from dataclasses import dataclass, field
from typing import Optional


@dataclass
class SupplierProduct:
    supplier_id: str
    supplier_url: str
    title: str
    description: str
    cost_price_usd: float
    shipping_cost_usd: float
    image_url: str
    images: list[str]
    category: str
    stock_quantity: int
    rating: float
    orders_count: int
    supplier: str = "aliexpress"
    variants: list[dict] = field(default_factory=list)
