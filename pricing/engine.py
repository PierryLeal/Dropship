"""
Motor de precificação dinâmica.

Estratégia padrão (custo em USD → preço BRL):
  1. Converte custo para BRL (custo_usd * taxa_cambio)
  2. Adiciona custo de frete estimado
  3. Aplica markup configurado (default 2.5x = 150% de margem bruta)
  4. Arredonda para preço psicológico (ex: R$ 89,90)
  5. Verifica margem mínima (default 30%)

Margem bruta = (preço_venda - custo_total) / preço_venda
"""

import logging
from dataclasses import dataclass

import requests

from config import settings

logger = logging.getLogger(__name__)


@dataclass
class PriceResult:
    cost_usd: float
    shipping_usd: float
    cost_brl: float
    selling_price: float
    gross_margin: float         # % margem bruta
    markup: float               # múltiplo aplicado
    exchange_rate: float

    @property
    def profit_brl(self) -> float:
        return self.selling_price - self.cost_brl

    def is_viable(self, min_margin: float = None) -> bool:
        threshold = min_margin or settings.min_profit_margin
        return self.gross_margin >= threshold


class PricingEngine:
    _exchange_rate: float = settings.usd_to_brl

    def __init__(self):
        self._markup = settings.default_markup
        self._min_margin = settings.min_profit_margin

    # ------------------------------------------------------------------
    # Câmbio
    # ------------------------------------------------------------------
    def refresh_exchange_rate(self) -> float:
        """Atualiza cotação USD/BRL via API pública gratuita."""
        try:
            resp = requests.get(
                "https://economia.awesomeapi.com.br/last/USD-BRL",
                timeout=5,
            )
            rate = float(resp.json()["USDBRL"]["bid"])
            PricingEngine._exchange_rate = rate
            logger.info(f"Câmbio atualizado: 1 USD = R$ {rate:.2f}")
            return rate
        except Exception as e:
            logger.warning(f"Falha ao atualizar câmbio, usando R$ {self._exchange_rate:.2f}: {e}")
            return self._exchange_rate

    # ------------------------------------------------------------------
    # Preço
    # ------------------------------------------------------------------
    def calculate(
        self,
        cost_usd: float,
        shipping_usd: float = 0.0,
        markup: float = None,
        exchange_rate: float = None,
    ) -> PriceResult:
        rate = exchange_rate or PricingEngine._exchange_rate
        effective_markup = markup or self._markup

        # Custo total em BRL (produto + frete + buffer de 5% para variação)
        total_cost_usd = cost_usd + shipping_usd
        cost_brl = total_cost_usd * rate * 1.05  # 5% buffer de câmbio

        # Preço de venda com markup
        raw_price = cost_brl * effective_markup

        # Arredondamento psicológico
        selling_price = self._psychological_price(raw_price)

        # Margem bruta
        gross_margin = (selling_price - cost_brl) / selling_price if selling_price > 0 else 0

        return PriceResult(
            cost_usd=cost_usd,
            shipping_usd=shipping_usd,
            cost_brl=cost_brl,
            selling_price=selling_price,
            gross_margin=gross_margin,
            markup=effective_markup,
            exchange_rate=rate,
        )

    def _psychological_price(self, price: float) -> float:
        """Converte para preço psicológico (ex: 86.3 → 89.90, 123.4 → 129.90)."""
        if price <= 0:
            return 0.0
        # Tabela de ranges e endings
        if price < 20:
            return self._round_to_ending(price, [9.90, 14.90, 19.90])
        elif price < 50:
            return self._round_to_next_five(price) - 0.10
        elif price < 100:
            return self._round_to_next_ten(price) - 0.10
        elif price < 200:
            ending = 9.90
            base = int(price / 10) * 10
            candidate = base + ending if base + ending > price else base + 10 + ending
            return candidate
        else:
            base = int(price / 50) * 50
            candidate = base + 49.90 if base + 49.90 > price else base + 99.90
            return candidate

    def _round_to_next_five(self, price: float) -> float:
        import math
        return math.ceil(price / 5) * 5

    def _round_to_next_ten(self, price: float) -> float:
        import math
        return math.ceil(price / 10) * 10

    def _round_to_ending(self, price: float, endings: list[float]) -> float:
        for e in sorted(endings):
            if e >= price:
                return e
        return endings[-1]

    # ------------------------------------------------------------------
    # Repricing (ajuste baseado em desempenho)
    # ------------------------------------------------------------------
    def suggest_reprice(
        self,
        current_price: float,
        cost_brl: float,
        days_without_sale: int,
        conversion_rate: float,
    ) -> tuple[float, str]:
        """
        Sugere novo preço e razão.
        Retorna (novo_preço, razão).
        """
        margin = (current_price - cost_brl) / current_price

        # Sem vendas por muito tempo → reduz até 20%
        if days_without_sale > 14 and margin > 0.40:
            new_price = self._psychological_price(current_price * 0.92)
            return new_price, "Redução de 8% por falta de vendas por 14+ dias"

        if days_without_sale > 7 and margin > 0.35:
            new_price = self._psychological_price(current_price * 0.95)
            return new_price, "Redução de 5% por falta de vendas por 7+ dias"

        # Alta conversão → pode aumentar
        if conversion_rate > 0.05 and margin < 0.50:
            new_price = self._psychological_price(current_price * 1.05)
            return new_price, "Aumento de 5% — alta conversão"

        return current_price, "Sem alteração necessária"
