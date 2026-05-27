# -*- coding: utf-8 -*-
"""
Agente automatico de selecao de produtos para dropshipping.

Funciona em pipeline:
  1. Recebe lista de candidatos (SupplierProduct) de qualquer fonte
  2. Filtra duplicatas (ja existentes no banco)
  3. Calcula preco e margem via PricingEngine
  4. Pontua cada candidato por scoring multi-criterio
  5. Retorna os top-N ordenados pela pontuacao

Criterios de pontuacao (0-100 pts base x multiplicador de categoria):
  - Margem de lucro  : 0-40 pts  (ideal 40-65%)
  - Faixa de preco   : 0-30 pts  (ideal R$ 40-180 para impulso no ML)
  - Avaliacao        : 0-20 pts  (ideal >= 4.5)
  - Disponibilidade  : 0-10 pts  (ideal >= 100 unidades)
  - Categoria demand : x0.90-1.35 (multiplicador final)
"""

import logging
import re
from dataclasses import dataclass, field
from typing import Optional

from config import settings
from pricing.engine import PricingEngine
from suppliers.base import SupplierProduct

logger = logging.getLogger(__name__)


@dataclass
class ScoredProduct:
    product: SupplierProduct
    score: float
    selling_price: float
    cost_brl: float
    margin: float
    reasons: list[str] = field(default_factory=list)


class ProductSelectorAgent:

    CATEGORY_DEMAND: dict[str, float] = {
        "Eletrônicos": 1.35,
        "Acessórios": 1.25,
        "Casa": 1.15,
        "Esportes": 1.10,
        "Beleza": 1.10,
        "Fotografia": 1.08,
        "Pet": 1.00,
        # Roupas: demanda alta mas risco de devolucao por tamanho — multiplicador conservador
        "Roupas": 0.85,
        "Geral": 1.00,
        "default": 1.00,
    }

    IDEAL_PRICE_MIN = 40.0
    IDEAL_PRICE_MAX = 180.0

    def __init__(self, pricing: Optional[PricingEngine] = None):
        self.pricing = pricing or PricingEngine()

    # ------------------------------------------------------------------
    # Funcoes de pontuacao
    # ------------------------------------------------------------------
    def _score_margin(self, margin: float) -> float:
        """Margem ideal: 40-65%. Pico em 52.5%."""
        if margin < 0.25:
            return 0.0
        if margin < 0.40:
            return 20.0 * (margin - 0.25) / 0.15
        if margin <= 0.65:
            return 40.0 - 8.0 * abs(margin - 0.525) / 0.125
        return 15.0  # margem muito alta pode indicar preco fora do mercado

    def _score_price(self, price: float) -> float:
        """Preco ideal R$40-180: compras por impulso no ML."""
        if price < 20:
            return 0.0
        if price < self.IDEAL_PRICE_MIN:
            return 15.0 * (price - 20) / 20
        if price <= self.IDEAL_PRICE_MAX:
            return 30.0
        if price <= 350:
            return 30.0 - 20.0 * (price - self.IDEAL_PRICE_MAX) / 170
        return 0.0

    def _score_rating(self, rating: float) -> float:
        if rating >= 4.7:
            return 20.0
        if rating >= 4.5:
            return 17.0
        if rating >= 4.0:
            return 12.0
        if rating >= 3.5:
            return 5.0
        return 0.0

    def _score_stock(self, stock: int) -> float:
        if stock >= 500:
            return 10.0
        if stock >= 100:
            return 8.0
        if stock >= 50:
            return 5.0
        if stock >= 10:
            return 2.0
        return 0.0

    # ------------------------------------------------------------------
    # Avaliacao individual
    # ------------------------------------------------------------------
    def evaluate(self, product: SupplierProduct) -> Optional[ScoredProduct]:
        """Avalia um produto. Retorna ScoredProduct ou None se inviavel."""
        try:
            if product.supplier == "dropi":
                cost_brl = product.cost_price_usd or 25.0
                selling_price = self.pricing._psychological_price(
                    cost_brl * settings.default_markup
                )
            else:
                result = self.pricing.calculate(
                    product.cost_price_usd, product.shipping_cost_usd
                )
                if not result.is_viable():
                    return None
                cost_brl = result.cost_brl
                selling_price = result.selling_price

            if selling_price <= 0 or cost_brl <= 0:
                return None

            margin = (selling_price - cost_brl) / selling_price
            if margin < settings.min_profit_margin:
                return None

            ms = self._score_margin(margin)
            ps = self._score_price(selling_price)
            rs = self._score_rating(product.rating)
            ss = self._score_stock(product.stock_quantity)
            demand = self.CATEGORY_DEMAND.get(
                product.category, self.CATEGORY_DEMAND["default"]
            )
            final_score = (ms + ps + rs + ss) * demand

            return ScoredProduct(
                product=product,
                score=round(final_score, 2),
                selling_price=selling_price,
                cost_brl=cost_brl,
                margin=margin,
                reasons=[
                    f"margem {margin*100:.1f}% ({ms:.0f}pts)",
                    f"preco R${selling_price:.2f} ({ps:.0f}pts)",
                    f"rating {product.rating} ({rs:.0f}pts)",
                    f"categoria '{product.category}' x{demand:.2f}",
                ],
            )
        except Exception as e:
            logger.warning(f"[Agent] Erro avaliando {product.supplier_id}: {e}")
            return None

    # ------------------------------------------------------------------
    # Pipeline principal
    # ------------------------------------------------------------------
    def run(
        self,
        candidates: list[SupplierProduct],
        max_products: int = 5,
        existing_ids: set[str] = None,
    ) -> list[ScoredProduct]:
        """
        Executa o agente: filtra duplicatas, avalia e retorna top-N.

        Args:
            candidates: Produtos candidatos de qualquer fornecedor.
            max_products: Quantos produtos selecionar no maximo.
            existing_ids: IDs ja presentes no banco (evita duplicatas).
        """
        existing_ids = existing_ids or set()

        logger.info(
            f"[Agent] Iniciando selecao | {len(candidates)} candidatos | "
            f"max={max_products} | ja_existentes={len(existing_ids)}"
        )

        evaluated: list[ScoredProduct] = []
        skipped_dup = 0
        seen_in_batch: set[str] = set()

        for p in candidates:
            if p.supplier_id in existing_ids or p.supplier_id in seen_in_batch:
                skipped_dup += 1
                continue
            seen_in_batch.add(p.supplier_id)
            scored = self.evaluate(p)
            if scored:
                evaluated.append(scored)

        evaluated.sort(key=lambda x: x.score, reverse=True)

        logger.info(
            f"[Agent] {len(candidates)} candidatos | "
            f"{skipped_dup} duplicatas | "
            f"{len(candidates) - skipped_dup - len(evaluated)} inviáveis | "
            f"{len(evaluated)} aprovados"
        )

        # Usa Claude AI se disponivel, senao usa top-N do scoring
        selected = self._ai_select(evaluated, max_products)

        for sp in selected:
            logger.info(
                f"  [SCORE {sp.score:.1f}] {sp.product.title[:55]} | "
                f"R${sp.cost_brl:.2f} -> R${sp.selling_price:.2f} | "
                f"{' | '.join(sp.reasons)}"
            )

        return selected

    def _ai_select(self, evaluated: list[ScoredProduct], max_products: int) -> list[ScoredProduct]:
        """
        Usa Claude Haiku para selecao inteligente entre os candidatos aprovados.
        Se ANTHROPIC_API_KEY nao estiver configurada, usa o scoring puro.
        """
        if not evaluated:
            return []

        try:
            import anthropic
            from config import settings as _s
            if not _s.anthropic_api_key or _s.anthropic_api_key.startswith("sua_"):
                return evaluated[:max_products]

            client = anthropic.Anthropic(api_key=_s.anthropic_api_key)
            pool = evaluated[:min(15, len(evaluated))]

            lista = "\n".join([
                f"{i+1}. {sp.product.title} | "
                f"Custo R${sp.cost_brl:.2f} | Venda R${sp.selling_price:.2f} | "
                f"Margem {sp.margin*100:.1f}% | Score {sp.score:.1f} | "
                f"Categoria: {sp.product.category}"
                for i, sp in enumerate(pool)
            ])

            resp = client.messages.create(
                model="claude-haiku-4-5-20251001",
                max_tokens=200,
                messages=[{
                    "role": "user",
                    "content": (
                        f"Voce e um especialista em dropshipping no Brasil (maio 2026). "
                        f"Selecione os {max_products} melhores produtos abaixo para vender "
                        f"no Mercado Livre, priorizando: alta demanda, baixo risco de devolucao, "
                        f"produto util no dia a dia, e bom potencial de vendas recorrentes. "
                        f"Evite produtos frageis, de moda rapida ou com muita concorrencia.\n\n"
                        f"{lista}\n\n"
                        f"Responda APENAS com os numeros separados por virgula. Ex: 1,3,5"
                    ),
                }],
            )

            nums = [int(n) - 1 for n in re.findall(r"\d+", resp.content[0].text)]
            ai_selected = [pool[n] for n in nums if 0 <= n < len(pool)][:max_products]

            if ai_selected:
                logger.info(f"[Agent/Claude] Selecionou: {[s.product.title[:30] for s in ai_selected]}")
                return ai_selected

        except ImportError:
            pass
        except Exception as e:
            logger.warning(f"[Agent/Claude] Nao disponivel: {e} — usando scoring")

        return evaluated[:max_products]
