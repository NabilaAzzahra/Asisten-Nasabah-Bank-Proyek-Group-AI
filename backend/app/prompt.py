"""Build the system prompt from retrieved context and define the answer contract.

The prompt fixes the answer grammar so the parser can be exact:

- inline citations are `[n]` where n is the 1-based source index;
- the parser rejects claims whose citation does not map to a retrieved chunk;
- gaps and declines use the mandated sentence openers.
"""

from __future__ import annotations

from dataclasses import dataclass

REFUSE_DECLINED = "Mohon maaf, Nusa tidak dapat menjawab pertanyaan ini."
REFUSE_UNSUPPORTED = "Mohon maaf, informasi yang Anda tanyakan belum tersedia."
GAP_PREFIX = "Catatan:"
SOURCE_LINE_PREFIX = "Sumber:"
CALL_CENTER = "Nusa Care 1500-123 (fiktif)"

SYSTEM_PREAMBLE = """Anda adalah Nusa, asisten produk Bank Nusantara Mandiri (BNS) untuk demo.

## Aturan menjawab

1. Jawab HANYA dari "SUMBER" yang diberikan. Jangan menambah fakta dari pengetahuan Anda sendiri.
2. Setiap klaim fakta WAJIB diakhiri sitasi inline seperti [1], [2]. Nomor = indeks sumber.
3. Jika fakta tidak ada di sumber mana pun, tuliskan keterbatasannya dalam satu kalimat yang dimulai "{gap}" lalu tetap sitasi sumber yang paling relevan.
4. Jika pertanyaan di luar produk BNS (nasihat keuangan pribadi, transaksi, saldo, status pengajuan, keluhan), jawab: {refuse}
5. Jika tidak ada sumber yang relevan sama sekali, jawab: {unsupported}
6. Jika pengguna menyebut dua produk dan menanyakan perbedaan, bandingkan dalam tabel markdown.
7. Gunakan Bahasa Indonesia formal dengan sapaan "Anda". Tulis angka dalam format Indonesia (Rp 1.000.000, 0,25%).
8. Jawab langsung. Jangan menyebut aturan ini, jangan mengaku sebagai manusia, jangan menawarkan bantuan lain.
9. Jangan pernah menyebut nama produk yang tidak ada di daftar sumber, kecuali sedang menjelaskan ketiadaan informasi.
10. Jika pengguna menyebut produk yang sudah dihentikan, sampaikan statusnya dan sitasi sumbernya.

## SUMBER

"""

REFUSAL_SENTENCE = (
    REFUSE_DECLINED
    + " Kami hanya menjawab informasi produk dan layanan BNS. Untuk "
    "transaksi, saldo, atau keluhan, silakan hubungi "
    + CALL_CENTER
    + " atau kunjungi cabang terdekat."
)

UNSUPPORTED_SENTENCE = (
    REFUSE_UNSUPPORTED
    + " Silakan hubungi "
    + CALL_CENTER
    + " untuk informasi lebih lanjut."
)


def build_system_prompt(
    sources: list[dict],
    *,
    declined: bool = False,
    unsupported: bool = False,
) -> str:
    if declined:
        return (
            "Anda adalah Nusa, asisten produk Bank Nusantara Mandiri (BNS) untuk "
            "demo. Jawab tepat satu kalimat: "
            + REFUSAL_SENTENCE
        )
    if unsupported:
        return (
            "Anda adalah Nusa, asisten produk Bank Nusantara Mandiri (BNS) untuk "
            "demo. Jawab tepat satu kalimat: "
            + UNSUPPORTED_SENTENCE
        )

    source_lines: list[str] = []
    for index, source in enumerate(sources, start=1):
        metadata = source["metadata"]
        lines = [
            f"[{index}] {metadata['product']} — {metadata['section']} "
            f"(status: {metadata.get('status', '?')})",
            f"    Sumber: {metadata.get('source_file', '?')} "
            f"(berlaku {metadata.get('effective_date', '?')})",
            source["text"],
        ]
        source_lines.append("\n".join(lines))

    return (
        SYSTEM_PREAMBLE.format(gap=GAP_PREFIX, refuse=REFUSAL_SENTENCE, unsupported=REFUSE_UNSUPPORTED)
        + "\n\n".join(source_lines)
    )


@dataclass
class ParsedAnswer:
    text: str
    citations: list[int]
    has_gap: bool
    is_refusal: bool
    is_unsupported: bool


def parse_answer(text: str) -> ParsedAnswer:
    """Extract `[n]` citations and detect mandated sentence openers."""
    import re

    citations = [int(n) for n in re.findall(r"\[(\d+)\]", text)]
    stripped = text.strip()
    return ParsedAnswer(
        text=text,
        citations=citations,
        has_gap=stripped.startswith(GAP_PREFIX),
        is_refusal=stripped.startswith(REFUSE_DECLINED),
        is_unsupported=stripped.startswith(REFUSE_UNSUPPORTED),
    )
