from pydantic_settings import BaseSettings
from pydantic import Field
from functools import lru_cache


class Settings(BaseSettings):
    # Shopify
    shopify_shop_url: str = ""
    shopify_api_key: str = ""
    shopify_api_secret: str = ""
    shopify_access_token: str = ""

    # AliExpress Affiliate
    aliexpress_app_key: str = ""
    aliexpress_app_secret: str = ""
    aliexpress_tracking_id: str = ""

    # Mercado Livre
    ml_client_id: str = ""
    ml_client_secret: str = ""
    ml_access_token: str = ""
    ml_refresh_token: str = ""

    # Dropi (fornecedor brasileiro - entrega rapida para ML)
    dropi_api_token: str = ""

    # TikTok Shop
    tiktok_app_key: str = ""
    tiktok_app_secret: str = ""
    tiktok_access_token: str = ""
    tiktok_shop_id: str = ""

    # DSers
    dsers_api_token: str = ""

    # CJ Dropshipping (armazem BR, produtos tipo mop/organizador/gadgets)
    cj_email: str = ""
    cj_api_key: str = ""

    # Anthropic Claude AI
    anthropic_api_key: str = ""

    # Telegram
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    # Database
    database_url: str = "sqlite:///./dropship.db"

    # Pricing
    default_markup: float = Field(default=2.5, alias="DEFAULT_MARKUP")
    min_profit_margin: float = 0.30
    usd_to_brl: float = 5.70

    # Automation intervals (seconds)
    product_sync_interval: int = 21600
    order_check_interval: int = 1800
    price_update_interval: int = 86400

    model_config = {"env_file": ".env", "case_sensitive": False, "populate_by_name": True}

    @staticmethod
    def _real(value: str) -> bool:
        return bool(value and not value.startswith("seu_") and "ABCDEFabcdef" not in value and value != "123456789:ABCDEFabcdef")

    @property
    def shopify_configured(self) -> bool:
        return self._real(self.shopify_shop_url) and self._real(self.shopify_access_token)

    @property
    def aliexpress_configured(self) -> bool:
        return self._real(self.aliexpress_app_key) and self._real(self.aliexpress_app_secret)

    @property
    def ml_configured(self) -> bool:
        return self._real(self.ml_client_id) and self._real(self.ml_client_secret) and self._real(self.ml_access_token)

    @property
    def tiktok_configured(self) -> bool:
        return self._real(self.tiktok_app_key) and self._real(self.tiktok_app_secret) and self._real(self.tiktok_access_token)

    @property
    def cj_configured(self) -> bool:
        return self._real(self.cj_email) and self._real(self.cj_api_key)

    @property
    def telegram_configured(self) -> bool:
        return self._real(self.telegram_bot_token) and self._real(self.telegram_chat_id)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
