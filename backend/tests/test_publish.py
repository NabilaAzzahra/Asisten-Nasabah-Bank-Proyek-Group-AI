from __future__ import annotations

import sys
import unittest
from dataclasses import replace
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.api import create_app  # noqa: E402
from app.chunking import REQUIRED_SECTIONS  # noqa: E402
from app.config import REPO_ROOT, load_settings  # noqa: E402
from app.ingestion import ExtractedDocument, Page, assemble_markdown  # noqa: E402
from app.retrieval import tokenize  # noqa: E402
from app.repo import Conflict, PublishRejected  # noqa: E402
from fakes import FakeRepo  # noqa: E402
from test_api import ANALYST, FakeStreamClient, FakeVerifier  # noqa: E402

METADATA = {
    "product": "Tabungan Baru",
    "slug": "tabungan-baru",
    "code": "BNS-TAB-999",
    "category": "tabungan",
}

BODY = """## Fitur
- Setoran awal Rp 100.000 [hal. 1].

## Syarat & Ketentuan
- Usia minimal 17 tahun [hal. 1].

## Biaya
- Biaya administrasi Rp 5.000 per bulan [hal. 1].

## Simulasi
- Saldo Rp 1.000.000 mendapat bunga 0,25% per tahun [hal. 1].

## Cara Pengajuan
- Ajukan melalui aplikasi Nusa Mobile [hal. 1].
"""


def _embed(text: str) -> list[float]:
    vector = [0.0] * 16
    for token in tokenize(text):
        vector[sum(map(ord, token)) % 16] += 1.0
    return vector


class FakeEmbedder:
    def encode_passages(self, texts: list[str]) -> list[list[float]]:
        return [_embed(text) for text in texts]

    def encode_query(self, text: str) -> list[float]:
        return _embed(text)


class FakeDraftWriter:
    def write(self, document, product):
        return BODY


class FakeDocumentStore:
    def put(self, path, data):
        pass


class FakeExtractor:
    def __call__(self, data):
        return ExtractedDocument(pages=[Page(number=1, text="Isi PDF")])


class VersionRaceRepo(FakeRepo):
    """A competitor inserts the next version number just before ours."""

    raced = False
    ready = False

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.ready = True

    def create_version(self, **fields):
        if self.ready and not self.raced:
            self.raced = True
            super().create_version(**fields)
            raise Conflict("simulated version race")
        return super().create_version(**fields)


class ProductRaceRepo(FakeRepo):
    """A competitor creates the new Product just before ours."""

    raced = False
    ready = False

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.ready = True

    def create_product(self, **fields):
        if self.ready and not self.raced:
            self.raced = True
            super().create_product(**fields)
            raise Conflict("simulated product race")
        return super().create_product(**fields)


class SourceDocumentRaceRepo(FakeRepo):
    """A competitor inserts the same PDF record just before ours."""

    raced = False
    ready = False

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.ready = True

    def create_source_document(self, **fields):
        if self.ready and not self.raced:
            self.raced = True
            super().create_source_document(**fields)
            raise Conflict("simulated source document race")
        return super().create_source_document(**fields)


class RejectingRepo(FakeRepo):
    """Another worker wins the Publication between the gate and the RPC."""

    def publish_version(self, version_id, chunks, published_by=None):
        raise PublishRejected("version is published and cannot be published")


class PublishTest(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = FakeRepo(REPO_ROOT / "content")
        self.verifier = FakeVerifier()
        self.verifier.identities["analyst-token"] = ANALYST
        self.embedder = FakeEmbedder()
        self.settings = replace(
            load_settings(),
            analyst_emails=(ANALYST.email,),
            supabase_service_key="",
            min_dense_similarity=0.5,
        )
        self.app = create_app(
            self.settings,
            repo=self.repo,
            embedder=self.embedder,
            chat_client=FakeStreamClient(),
            verifier=self.verifier,
        )
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.headers = {"Authorization": "Bearer analyst-token"}

    def _client(self, **overrides):
        settings = replace(self.settings, **overrides)
        app = create_app(
            settings,
            repo=self.repo,
            embedder=self.embedder,
            chat_client=FakeStreamClient(),
            verifier=self.verifier,
        )
        client = TestClient(app)
        client.__enter__()
        self.addCleanup(client.__exit__, None, None, None)
        return client

    def _draft(
        self, markdown: str = BODY, status: str = "active"
    ) -> tuple[dict, dict]:
        product = self.repo.get_product(METADATA["slug"])
        if product is None:
            product = self.repo.create_product(
                slug=METADATA["slug"],
                product=METADATA["product"],
                code=METADATA["code"],
                category=METADATA["category"],
                status=status,
            )
        versions = self.repo.list_versions(product["id"])
        version = self.repo.create_version(
            product_id=product["id"],
            version=max((row["version"] for row in versions), default=0) + 1,
            markdown=assemble_markdown(
                {**METADATA, "status": status}, markdown
            ),
            status="draft",
        )
        return product, version

    def _add_eval_cases(self, product: dict) -> None:
        for section in REQUIRED_SECTIONS:
            self.repo.add_eval_case(
                product_id=product["id"],
                question=f"Apa {section} {METADATA['product']}?",
                expected_slug=METADATA["slug"],
                expected_section=section,
            )

    def _publish(self, version: dict):
        return self.client.post(
            f"/api/admin/versions/{version['id']}/publish", headers=self.headers
        )

    def test_publish_makes_the_product_answerable_immediately(self) -> None:
        product, version = self._draft()
        self._add_eval_cases(product)

        response = self._publish(version)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["status"], "published")
        self.assertEqual(
            self.repo.get_version(version["id"])["status"], "published"
        )

        result = self.app.state.retriever.search("Apa biaya Tabungan Baru?")
        self.assertTrue(
            any(
                chunk.metadata["slug"] == METADATA["slug"]
                for chunk in result.chunks
            ),
            result.ids,
        )

    def test_publish_creates_missing_eval_cases(self) -> None:
        product, version = self._draft()
        self.assertEqual(self.repo.list_eval_cases(product["id"]), [])

        response = self._publish(version)
        self.assertEqual(response.status_code, 200, response.text)

        cases = self.repo.list_eval_cases(product["id"])
        self.assertEqual(len(cases), len(REQUIRED_SECTIONS))
        self.assertEqual(
            {case["expected_section"] for case in cases}, set(REQUIRED_SECTIONS)
        )
        self.assertTrue(
            all(case["expected_slug"] == METADATA["slug"] for case in cases)
        )

    def test_publish_serves_the_product_row_identity(self) -> None:
        product, version = self._draft()
        self.repo.update_product(
            product["id"],
            product="Tabungan Resmi",
            code="BNS-RES-9",
            category="deposito",
            status="discontinued",
        )

        response = self._publish(version)
        self.assertEqual(response.status_code, 200, response.text)

        chunks = [
            chunk
            for chunk in self.repo.list_chunks()
            if chunk["metadata"]["slug"] == METADATA["slug"]
        ]
        self.assertTrue(chunks)
        for chunk in chunks:
            self.assertEqual(chunk["metadata"]["product"], "Tabungan Resmi")
            self.assertEqual(chunk["metadata"]["code"], "BNS-RES-9")
            self.assertEqual(chunk["metadata"]["category"], "deposito")
            self.assertEqual(chunk["metadata"]["status"], "discontinued")

    def test_product_update_syncs_served_chunk_metadata(self) -> None:
        product, version = self._draft()
        self._add_eval_cases(product)
        self.assertEqual(self._publish(version).status_code, 200)

        response = self.client.put(
            f"/api/admin/products/{product['id']}",
            headers=self.headers,
            json={
                "product": METADATA["product"],
                "code": "BNS-NEW-1",
                "category": METADATA["category"],
                "status": "discontinued",
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["status"], "discontinued")

        chunks = [
            chunk
            for chunk in self.repo.list_chunks()
            if chunk["metadata"]["slug"] == METADATA["slug"]
        ]
        self.assertTrue(chunks)
        self.assertTrue(
            all(
                chunk["metadata"]["status"] == "discontinued"
                and chunk["metadata"]["code"] == "BNS-NEW-1"
                for chunk in chunks
            )
        )

        result = self.app.state.retriever.search("Apa biaya Tabungan Baru?")
        served = [
            chunk
            for chunk in result.chunks
            if chunk.metadata["slug"] == METADATA["slug"]
        ]
        self.assertTrue(served)
        self.assertTrue(
            all(chunk.metadata["status"] == "discontinued" for chunk in served)
        )

    def test_product_update_rejects_a_duplicate_code(self) -> None:
        product, _ = self._draft()
        self.repo.create_product(
            slug="kode-lain",
            product="Kode Lain",
            code="BNS-OTHER-1",
            category="tabungan",
        )

        response = self.client.put(
            f"/api/admin/products/{product['id']}",
            headers=self.headers,
            json={
                "product": METADATA["product"],
                "code": "bns-other-1",
                "category": METADATA["category"],
                "status": METADATA.get("status", "active"),
            },
        )
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(
            self.repo.get_product_by_id(product["id"])["code"],
            METADATA["code"],
        )

    def test_product_update_rejects_an_unknown_product(self) -> None:
        response = self.client.put(
            "/api/admin/products/00000000-0000-0000-0000-000000000000",
            headers=self.headers,
            json={
                "product": METADATA["product"],
                "code": METADATA["code"],
                "category": METADATA["category"],
                "status": "active",
            },
        )
        self.assertEqual(response.status_code, 404, response.text)

    def test_publish_reports_the_per_question_gate(self) -> None:
        product, version = self._draft()

        response = self._publish(version)
        self.assertEqual(response.status_code, 200, response.text)
        gate = response.json()["gate"]
        self.assertTrue(gate["ok"])
        self.assertEqual(len(gate["questions"]), len(REQUIRED_SECTIONS))
        self.assertTrue(all(item["passed"] for item in gate["questions"]))
        self.assertTrue(all(item["top_hits"] for item in gate["questions"]))

    def test_discontinued_product_gains_one_availability_case(self) -> None:
        product, version = self._draft(status="discontinued")

        response = self._publish(version)
        self.assertEqual(response.status_code, 200, response.text)

        questions = [
            case["question"] for case in self.repo.list_eval_cases(product["id"])
        ]
        availability = f"Apakah {METADATA['product']} masih tersedia?"
        self.assertEqual(questions.count(availability), 1)
        self.assertEqual(len(questions), len(REQUIRED_SECTIONS) + 1)

    def test_availability_case_is_not_duplicated_on_republish(self) -> None:
        product, first = self._draft(status="discontinued")
        self.assertEqual(self._publish(first).status_code, 200)

        second = self._draft(status="discontinued")[1]
        self.assertEqual(self._publish(second).status_code, 200)

        availability = f"Apakah {METADATA['product']} masih tersedia?"
        questions = [
            case["question"] for case in self.repo.list_eval_cases(product["id"])
        ]
        self.assertEqual(questions.count(availability), 1)

    def test_preview_does_not_persist_eval_cases(self) -> None:
        product, version = self._draft()

        response = self.client.get(
            f"/api/admin/versions/{version['id']}/preview", headers=self.headers
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len(response.json()["questions"]), len(REQUIRED_SECTIONS))
        self.assertEqual(self.repo.list_eval_cases(product["id"]), [])

    def test_gate_requires_the_dense_threshold_even_when_the_chunk_is_found(
        self,
    ) -> None:
        product, version = self._draft()
        self.repo.add_eval_case(
            product_id=product["id"],
            question="- Setoran awal Rp 100.000 [hal. 1].",
            expected_slug=METADATA["slug"],
            expected_section="Fitur",
        )
        client = self._client(min_dense_similarity=2.0)

        response = client.post(
            f"/api/admin/versions/{version['id']}/publish", headers=self.headers
        )
        self.assertEqual(response.status_code, 422, response.text)
        question = response.json()["detail"]["questions"][0]
        self.assertFalse(question["passed"])
        self.assertEqual(question["reason"], "below_threshold")
        self.assertTrue(question["top_hits"])

    def test_failing_gate_names_the_question_and_changes_nothing(self) -> None:
        product, first = self._draft()
        self._add_eval_cases(product)
        self.assertEqual(self._publish(first).status_code, 200)
        first_chunks = self.repo.list_chunks(first["id"])
        self.assertTrue(first_chunks)

        second = self._draft(BODY.replace("Rp 100.000", "Rp 200.000"))[1]
        self.repo.add_eval_case(
            product_id=product["id"],
            question="Apa biaya Tabungan Baru?",
            expected_slug="produk-lain",
            expected_section="Biaya",
        )

        response = self._publish(second)
        self.assertEqual(response.status_code, 422, response.text)
        questions = response.json()["detail"]["questions"]
        failing = next(item for item in questions if not item["passed"])
        self.assertEqual(failing["question"], "Apa biaya Tabungan Baru?")
        self.assertEqual(failing["expected_slug"], "produk-lain")
        self.assertEqual(failing["expected_section"], "Biaya")
        self.assertEqual(failing["reason"], "no_chunk")
        self.assertTrue(0 < len(failing["top_hits"]) <= 3)
        self.assertEqual(
            set(failing["top_hits"][0]), {"slug", "section", "similarity"}
        )
        self.assertEqual(self.repo.get_version(second["id"])["status"], "draft")
        self.assertEqual(self.repo.list_chunks(second["id"]), [])
        self.assertEqual(
            self.repo.get_version(first["id"])["status"], "published"
        )
        self.assertEqual(self.repo.list_chunks(first["id"]), first_chunks)

    def test_republishing_the_previous_version_restores_its_chunks(self) -> None:
        product, first = self._draft()
        self._add_eval_cases(product)
        self.assertEqual(self._publish(first).status_code, 200)

        second = self._draft(BODY.replace("Rp 100.000", "Rp 200.000"))[1]
        self.assertEqual(self._publish(second).status_code, 200)
        self.assertEqual(
            self.repo.get_version(first["id"])["status"], "archived"
        )
        self.assertEqual(self.repo.list_chunks(first["id"]), [])

        response = self._publish(first)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(
            self.repo.get_version(first["id"])["status"], "published"
        )
        self.assertEqual(
            self.repo.get_version(second["id"])["status"], "archived"
        )
        chunks = self.repo.list_chunks(first["id"])
        self.assertTrue(any("Rp 100.000" in chunk["text"] for chunk in chunks))

    def test_preview_is_a_dry_run(self) -> None:
        product, version = self._draft()
        self._add_eval_cases(product)

        response = self.client.get(
            f"/api/admin/versions/{version['id']}/preview", headers=self.headers
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["ok"])
        self.assertEqual(len(response.json()["chunks"]), 5)
        self.assertEqual(self.repo.get_version(version["id"])["status"], "draft")

    def test_publish_records_the_analyst_and_time(self) -> None:
        product, version = self._draft()
        self._add_eval_cases(product)

        response = self._publish(version)
        self.assertEqual(response.status_code, 200, response.text)

        records = self.repo.list_publications(product["id"])
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["version_id"], version["id"])
        self.assertEqual(records[0]["published_by"], ANALYST.sub)
        self.assertTrue(records[0]["published_at"])

    def test_publish_records_a_smoke_result(self) -> None:
        product, version = self._draft()
        self._add_eval_cases(product)

        response = self._publish(version)
        self.assertEqual(response.status_code, 200, response.text)
        smoke = self.app.state.smoke
        self.assertTrue(smoke["ok"])
        self.assertEqual(smoke["product"], METADATA["slug"])
        self.assertEqual(smoke["questions"], len(REQUIRED_SECTIONS))
        self.assertTrue(smoke["checked_at"])

    def test_health_is_ok_after_a_successful_publish(self) -> None:
        product, version = self._draft()
        self._add_eval_cases(product)
        self.assertEqual(self._publish(version).status_code, 200)

        health = self.client.get("/api/health").json()
        self.assertEqual(health["status"], "ok")
        self.assertEqual(
            health["chunks"]["cached"], health["chunks"]["served"]
        )
        self.assertTrue(health["smoke"]["ok"])

    def test_a_failed_reload_still_publishes_and_degrades_health(self) -> None:
        product, version = self._draft()
        self._add_eval_cases(product)

        def boom():
            raise RuntimeError("bm25 boom")

        self.app.state.retriever.reload = boom
        response = self._publish(version)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(
            self.repo.get_version(version["id"])["status"], "published"
        )

        health = self.client.get("/api/health").json()
        self.assertEqual(health["status"], "degraded")
        self.assertNotEqual(
            health["chunks"]["cached"], health["chunks"]["served"]
        )

    def test_a_failed_reload_degrades_health_even_when_counts_match(self) -> None:
        product, first = self._draft()
        self._add_eval_cases(product)
        self.assertEqual(self._publish(first).status_code, 200)

        second = self._draft()[1]

        def boom():
            raise RuntimeError("bm25 boom")

        self.app.state.retriever.reload = boom
        self.assertEqual(self._publish(second).status_code, 200)

        health = self.client.get("/api/health").json()
        self.assertEqual(
            health["chunks"]["cached"], health["chunks"]["served"]
        )
        self.assertEqual(health["status"], "degraded")

    def test_republishing_an_archived_version_adds_another_record(self) -> None:
        product, first = self._draft()
        self._add_eval_cases(product)
        self.assertEqual(self._publish(first).status_code, 200)
        second = self._draft()[1]
        self.assertEqual(self._publish(second).status_code, 200)

        response = self._publish(first)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(
            [row["version_id"] for row in self.repo.list_publications(product["id"])],
            [first["id"], second["id"], first["id"]],
        )

    def test_publishing_an_already_published_version_is_rejected(self) -> None:
        product, version = self._draft()
        self._add_eval_cases(product)
        self.assertEqual(self._publish(version).status_code, 200)

        response = self._publish(version)
        self.assertEqual(response.status_code, 409, response.text)

    def test_a_lost_publish_race_fails_cleanly(self) -> None:
        repo = RejectingRepo(REPO_ROOT / "content")
        app = create_app(
            self.settings,
            repo=repo,
            embedder=self.embedder,
            chat_client=FakeStreamClient(),
            verifier=self.verifier,
        )
        client = TestClient(app)
        client.__enter__()
        self.addCleanup(client.__exit__, None, None, None)
        product = repo.create_product(
            slug=METADATA["slug"],
            product=METADATA["product"],
            code=METADATA["code"],
            category=METADATA["category"],
        )
        version = repo.create_version(
            product_id=product["id"],
            version=1,
            markdown=assemble_markdown(METADATA, BODY),
            status="draft",
        )
        for section in REQUIRED_SECTIONS:
            repo.add_eval_case(
                product_id=product["id"],
                question=f"Apa {section} {METADATA['product']}?",
                expected_slug=METADATA["slug"],
                expected_section=section,
            )

        response = client.post(
            f"/api/admin/versions/{version['id']}/publish", headers=self.headers
        )
        self.assertEqual(response.status_code, 409, response.text)

    def _upload(self, repo):
        app = create_app(
            self.settings,
            repo=repo,
            embedder=self.embedder,
            chat_client=FakeStreamClient(),
            verifier=self.verifier,
            draft_writer=FakeDraftWriter(),
            document_store=FakeDocumentStore(),
            extractor=FakeExtractor(),
        )
        client = TestClient(app)
        client.__enter__()
        self.addCleanup(client.__exit__, None, None, None)
        return client.post(
            "/api/admin/documents",
            headers=self.headers,
            files={"file": ("produk.pdf", b"%PDF-1.4", "application/pdf")},
            data={
                "product": METADATA["product"],
                "slug": METADATA["slug"],
                "code": METADATA["code"],
                "category": METADATA["category"],
            },
        )

    def test_upload_for_an_existing_product_keeps_its_identity(self) -> None:
        repo = FakeRepo(REPO_ROOT / "content")
        product = repo.create_product(
            slug=METADATA["slug"],
            product="Tabungan Resmi",
            code="BNS-RES-9",
            category="deposito",
            status="discontinued",
        )

        response = self._upload(repo)
        self.assertEqual(response.status_code, 200, response.text)

        version = repo.list_versions(product["id"])[0]
        self.assertIn('product: "Tabungan Resmi"', version["markdown"])
        self.assertIn('code: "BNS-RES-9"', version["markdown"])
        self.assertIn('category: "deposito"', version["markdown"])
        self.assertIn('status: "discontinued"', version["markdown"])

    def test_concurrent_upload_retries_the_version_number_once(self) -> None:
        repo = VersionRaceRepo(REPO_ROOT / "content")

        response = self._upload(repo)
        self.assertEqual(response.status_code, 200, response.text)
        product = repo.get_product(METADATA["slug"])
        self.assertEqual(
            [item["version"] for item in repo.list_versions(product["id"])], [2, 1]
        )

    def test_concurrent_upload_recovers_when_the_product_was_just_created(
        self,
    ) -> None:
        repo = ProductRaceRepo(REPO_ROOT / "content")

        response = self._upload(repo)
        self.assertEqual(response.status_code, 200, response.text)
        product = repo.get_product(METADATA["slug"])
        self.assertEqual(len(repo.list_versions(product["id"])), 1)

    def test_concurrent_upload_of_the_same_pdf_does_not_500(self) -> None:
        repo = SourceDocumentRaceRepo(REPO_ROOT / "content")

        response = self._upload(repo)
        self.assertEqual(response.status_code, 200, response.text)


if __name__ == "__main__":
    unittest.main()
