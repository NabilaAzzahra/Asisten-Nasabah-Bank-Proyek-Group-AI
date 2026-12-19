"""Pure scoring functions. No model, no I/O."""

from __future__ import annotations

from .cases import EvalCase

EMPTY_SECTION = ""


def expected_pairs(case: EvalCase) -> set[tuple[str, str]]:
    if case.expected is None:
        return set()
    sections = case.expected.sections or (EMPTY_SECTION,)
    return {
        (product, section)
        for product in case.expected.products
        for section in sections
    }


def _pair_matches(pair: tuple[str, str], ref: tuple[str, str]) -> bool:
    slug, section = ref
    expected_slug, expected_section = pair
    if slug != expected_slug:
        return False
    return expected_section == EMPTY_SECTION or section == expected_section


def retrieval_score(
    case: EvalCase, refs: list[tuple[str, str]], k: int = 5
) -> tuple[float, float, float]:
    """Return (section recall@k, product recall@k, MRR)."""
    pairs = expected_pairs(case)
    if not pairs:
        return 0.0, 0.0, 0.0

    top = refs[:k]
    found = 0
    first_rank: int | None = None

    for pair in pairs:
        for rank, ref in enumerate(top, start=1):
            if _pair_matches(pair, ref):
                found += 1
                if first_rank is None or rank < first_rank:
                    first_rank = rank
                break

    products = {product for product, _ in pairs}
    found_products = {
        product
        for product in products
        if any(slug == product for slug, _ in top)
    }

    recall = found / len(pairs)
    product_recall = len(found_products) / len(products)
    mrr = 1.0 / first_rank if first_rank else 0.0
    return recall, product_recall, mrr
