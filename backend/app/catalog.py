"""Catalog and holdings projections from the database.

`content/catalog.yaml` is seed input only; the served product list comes from
the `products` table, so a Publication appears without a restart.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Product:
    slug: str
    product: str
    code: str
    category: str
    status: str

    @property
    def discontinued(self) -> bool:
        return self.status == "discontinued"


@lru_cache(maxsize=4)
def _load(path: str) -> dict[str, Product]:
    payload = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    products: dict[str, Product] = {}
    for entry in payload["products"]:
        products[entry["slug"]] = Product(
            slug=entry["slug"],
            product=entry["product"],
            code=entry["code"],
            category=entry["category"],
            status=entry["status"],
        )
    return products


def load_catalog(content_dir: Path) -> dict[str, Product]:
    return _load(str(content_dir / "catalog.yaml"))


# The starter set every new demo user receives. Deliberately three different
# categories so the sidebar shows more than one kind of question.
STARTER_SLUGS: tuple[str, ...] = (
    "tabungan-nusantara",
    "kartu-kredit-nusantara-gold",
    "deposito-nusantara-6-bulan",
)

# Three to four questions per held product. Each one is answerable from the
# corpus alone, and together they exercise fees, eligibility, rates, and
# comparison — the four things people actually ask a bank bot.
STARTER_QUESTIONS: dict[str, tuple[str, ...]] = {
    "tabungan-nusantara": (
        "Berapa biaya administrasi bulanan Tabungan Nusantara?",
        "Berapa setoran awal untuk membuka Tabungan Nusantara?",
        "Berapa suku bunga Tabungan Nusantara?",
        "Apa perbedaan Tabungan Nusantara dan Tabungan Nusantara Prima?",
    ),
    "kartu-kredit-nusantara-gold": (
        "Kapan iuran tahunan Kartu Kredit Nusantara Gold dibebaskan?",
        "Berapa limit Kartu Kredit Nusantara Gold?",
        "Apa syarat pengajuan Kartu Kredit Nusantara Gold?",
        "Apa perbedaan biaya Kartu Kredit Nusantara Gold dan Platinum?",
    ),
    "deposito-nusantara-6-bulan": (
        "Berapa suku bunga Deposito Berjangka Nusantara 6 bulan?",
        "Berapa setoran minimum Deposito Berjangka Nusantara?",
        "Apa penalti pencairan Deposito Berjangka Nusantara sebelum jatuh tempo?",
        "Apa perbedaan Deposito Berjangka Nusantara 6 bulan dan 12 bulan?",
    ),
}


def starter_questions(slug: str, name: str) -> list[str]:
    preset = STARTER_QUESTIONS.get(slug)
    if preset:
        return list(preset)
    return [
        f"Apa fitur utama {name}?",
        f"Berapa biaya {name}?",
        f"Apa syarat mengajukan {name}?",
    ]


def holdings(rows: list[dict], products: list[dict]) -> list[dict]:
    """Join a user's holdings to the database Products, including discontinued."""
    catalog = {product["slug"]: product for product in products}

    result: list[dict] = []
    for row in rows:
        product = catalog.get(row["slug"])
        if product is None:
            # Product deleted under an existing user: skip, don't crash.
            continue
        account_no = row["account_no"]
        result.append(
            {
                "slug": product["slug"],
                "product": product["product"],
                "code": product["code"],
                "category": product["category"],
                "status": row["status"],
                "catalog_status": product["status"],
                "account_masked": f"•••• {account_no[-4:]}",
                "opened_at": row["opened_at"],
                "starter_questions": starter_questions(
                    product["slug"], product["product"]
                ),
            }
        )

    # Keep the starter order stable (Tabungan first) instead of relying on the
    # alphabet, which currently opens the sidebar with the deposit.
    result.sort(
        key=lambda entry: (
            STARTER_SLUGS.index(entry["slug"])
            if entry["slug"] in STARTER_SLUGS
            else len(STARTER_SLUGS),
            entry["slug"],
        )
    )
    return result


def public_catalog(products: list[dict]) -> list[dict]:
    """Served, non-discontinued Products; callers pass published rows only."""
    return [
        {
            "slug": product["slug"],
            "product": product["product"],
            "code": product["code"],
            "category": product["category"],
            "status": product["status"],
            "starter_questions": starter_questions(
                product["slug"], product["product"]
            ),
        }
        for product in products
        if product["status"] != "discontinued"
    ]
