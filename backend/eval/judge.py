"""LLM-as-judge: faithfulness and citation support.

The judge is a separate completion from the answering model, with its own pinned
model (`EVAL_MODEL`). It sees exactly the numbered sources the answer was given,
so "does [2] support this sentence" is a well-posed question.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from app.omniroute import ChatClient, OmniRouteError

JUDGE_PROMPT = """Anda adalah auditor RAG. Nilai JAWABAN hanya berdasarkan SUMBER yang diberikan.

PERTANYAAN:
{question}

SUMBER:
{sources}

JAWABAN:
{answer}

Nilai dua hal:

1. faithful — true jika setiap klaim fakta dalam jawaban didukung oleh SUMBER.
   false jika ada fakta yang tidak muncul di SUMBER, atau angka/ketentuan yang
   berbeda dari SUMBER.
2. citation_correct — true jika setiap penanda [n] menunjuk sumber yang memang
   memuat klaim tersebut dan semua klaim fakta punya penanda. false jika ada
   penanda yang menunjuk sumber salah, penanda di luar rentang, atau klaim fakta
   tanpa penanda.

Jawab HANYA JSON:
{{"faithful": true, "citation_correct": true, "explanation": "satu kalimat"}}"""


@dataclass
class AuditResult:
    faithful: bool
    citation_correct: bool
    explanation: str


class JudgeError(RuntimeError):
    pass


class LLMJudge:
    def __init__(self, client: ChatClient, model: str) -> None:
        self.client = client
        self.model = model

    def audit(self, question: str, answer: str, sources: list[dict]) -> AuditResult:
        numbered = "\n\n".join(
            f"[{index}] {source['metadata']['product']} — "
            f"{source['metadata']['section']}\n{source['text']}"
            for index, source in enumerate(sources, start=1)
        )
        prompt = JUDGE_PROMPT.format(
            question=question, sources=numbered, answer=answer
        )

        try:
            completion = self.client.complete(
                [{"role": "user", "content": prompt}],
                model=self.model,
                json_mode=True,
                temperature=0.0,
            )
        except OmniRouteError as exc:
            raise JudgeError(f"judge request failed: {exc}") from exc

        payload = extract_json(completion.text)
        if payload is None:
            raise JudgeError(f"judge returned non-JSON: {completion.text[:200]!r}")

        return AuditResult(
            faithful=bool(payload.get("faithful", False)),
            citation_correct=bool(payload.get("citation_correct", False)),
            explanation=str(payload.get("explanation", ""))[:300],
        )


def extract_json(text: str) -> dict | None:
    """Tolerate fenced blocks and stray prose around the JSON object."""
    if not text:
        return None
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    candidate = fenced.group(1) if fenced else text
    brace = re.search(r"\{.*\}", candidate, re.DOTALL)
    if not brace:
        return None
    try:
        payload = json.loads(brace.group(0))
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None
