"""Deterministic scope rules: the half of the out-of-scope defence that a dense
similarity threshold cannot do.

The gate rejects "nothing in the corpus is close". These rules reject "something
in the corpus is close, but this is the customer's own account, a transaction, a
complaint, an application status, or a request for financial advice".
"""

from __future__ import annotations

import re
from dataclasses import dataclass

REFUSAL_REASONS = (
    "account_data",
    "transaction",
    "advice",
    "complaint",
    "out_of_corpus",
    "application_status",
)


@dataclass(frozen=True)
class ScopeDecision:
    allowed: bool
    reason: str | None = None
    pattern: str | None = None


def _rule(reason: str, *patterns: str) -> tuple[str, list[re.Pattern[str]]]:
    return reason, [re.compile(pattern, re.IGNORECASE) for pattern in patterns]


# Order matters: the first matching rule wins. Account data before advice, so
# "berapa denda tagihan saya" is reported as account data rather than advice.
RULES = (
    _rule(
        "account_data",
        r"\b(saldo|mutasi)\b[^.?!]{0,40}\b(saya|aku)\b",
        r"\b(tagihan|denda|limit)\b[^.?!]{0,40}\b(saya|aku)\b",
        r"\b(saldo|mutasi)\s+(rekening|tabungan)\b",
        r"\brekening saya\b",
    ),
    _rule(
        "transaction",
        r"\b(tolong|mau|ingin|bantu|bisa)\b[^.?!]{0,25}\b(transfer|kirim uang|setor tunai|tarik tunai)\b",
        r"\btransfer\b[^.?!]{0,20}\b(ke|dari)\b",
    ),
    _rule(
        "application_status",
        r"\b(sudah|belum) disetujui\b",
        r"\bstatus\s+(pengajuan|aplikasi|kredit)\b",
        r"\bpengajuan\b[^.?!]{0,25}\b(ditolak|disetujui)\b",
        r"\bditolak\b",
    ),
    _rule("complaint", r"\b(komplain|keluhan|mengeluh)\b"),
    _rule(
        "advice",
        r"\b(rekomendasi|rekomendasikan|saran|sebaiknya|lebih baik|pilih mana|mana yang cocok|cocok untuk saya|terbaik untuk saya)\b",
        r"\b(bunga|suku bunga)\b[^.?!]{0,30}\b(lebih tinggi|tertinggi)\b",
        r"\bsaya (harus|sebaiknya) (pilih|ambil)\b",
    ),
    _rule(
        "out_of_corpus",
        r"\b(kurs|nilai tukar|harga emas|saham|reksa dana|kripto|bitcoin|ethereum)\b",
    ),
)


def classify_scope(question: str) -> ScopeDecision:
    for reason, patterns in RULES:
        for pattern in patterns:
            if pattern.search(question):
                return ScopeDecision(False, reason, pattern.pattern)
    return ScopeDecision(True)
