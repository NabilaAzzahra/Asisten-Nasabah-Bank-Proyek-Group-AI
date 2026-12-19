from __future__ import annotations

import json
import sys
import unittest
from contextlib import redirect_stderr
from dataclasses import replace
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.api import create_app  # noqa: E402
from app.auth import Identity, InvalidToken  # noqa: E402
from app.config import REPO_ROOT, load_settings  # noqa: E402
from app.omniroute import StreamEvent  # noqa: E402
from app.retrieval import RetrievalResult, ScoredChunk  # noqa: E402
from fakes import FakeRepo  # noqa: E402

METADATA = {
    "slug": "tabungan-nusantara",
    "product": "Tabungan Nusantara",
    "section": "Biaya",
    "status": "active",
    "effective_date": "2026-01-01",
    "aliases": "",
}

USER = Identity(sub="user-1", email="siti@example.com", name="Siti Aminah")
ANALYST = Identity(sub="analyst-1", email="analis@example.com", name="Analis")


class FakeVerifier:
    """Maps bearer tokens to identities; unknown tokens are rejected."""

    def __init__(self) -> None:
        self.identities: dict[str, Identity] = {}

    def verify(self, token: str) -> Identity:
        try:
            return self.identities[token]
        except KeyError as exc:
            raise InvalidToken(token) from exc


class FakeRetriever:
    def __init__(self, gate_passed: bool = True) -> None:
        self.gate_passed = gate_passed
        self.queries: list[str] = []
        self.chunk_count = 0

    def search(self, query: str, filters=None, top_k=None) -> RetrievalResult:
        self.queries.append(query)
        if not self.gate_passed:
            return RetrievalResult(query, [], False, 0.41)
        chunk = ScoredChunk(
            id="tabungan-nusantara::biaya",
            text="Biaya administrasi Rp 5.000 per bulan.",
            metadata=METADATA,
            dense_similarity=0.91,
        )
        return RetrievalResult(query, [chunk], True, 0.91, mentioned_products=[])


class FakeStreamClient:
    def __init__(self) -> None:
        self.messages: list[dict] = []

    async def stream(self, messages, **kwargs):
        self.messages = messages
        yield StreamEvent(delta="Biaya administrasi ")
        yield StreamEvent(delta="Rp 5.000 per bulan [1].")
        yield StreamEvent(done=True)


class ApiTest(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = FakeRepo(REPO_ROOT / "content")
        self.repo.add_holding(
            user_id="user-1",
            slug="tabungan-nusantara",
            account_no="8123456789",
            opened_at="2026-01-01T00:00:00+00:00",
        )
        self.verifier = FakeVerifier()
        self.verifier.identities["user-token"] = USER
        self.verifier.identities["analyst-token"] = ANALYST
        self.retriever = FakeRetriever()
        self.retriever.chunk_count = len(self.repo.list_chunks())
        self.llm = FakeStreamClient()
        app = create_app(
            replace(
                load_settings(),
                analyst_emails=(ANALYST.email,),
                supabase_service_key="",
            ),
            retriever=self.retriever,
            chat_client=self.llm,
            verifier=self.verifier,
            repo=self.repo,
        )
        self.app = app
        self.client = TestClient(app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def auth(self, token: str = "user-token") -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    def test_health(self) -> None:
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")
        self.assertEqual(response.json()["datastore"], "ok")
        self.assertTrue(response.json()["build"])
        self.assertGreater(response.json()["published_products"], 0)

    def test_health_names_an_unconfigured_datastore(self) -> None:
        app = create_app(
            replace(
                load_settings(),
                analyst_emails=(),
                supabase_service_key="",
            ),
            retriever=self.retriever,
            chat_client=self.llm,
            verifier=self.verifier,
            repo=None,
        )
        with TestClient(app) as client:
            response = client.get("/api/health")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["datastore"], "unconfigured")

    def test_startup_warns_about_missing_analyst_accounts(self) -> None:
        settings = replace(
            load_settings(),
            analyst_emails=("boss@example.com",),
            supabase_service_key="service-key",
        )
        app = create_app(
            settings,
            retriever=self.retriever,
            chat_client=self.llm,
            verifier=self.verifier,
            repo=self.repo,
        )
        stderr = StringIO()
        with patch("supabase.create_client") as create, patch(
            "app.api.sync_reserved_analyst_emails"
        ) as sync, patch(
            "app.api.missing_analyst_accounts",
            return_value=("boss@example.com",),
        ) as check, redirect_stderr(stderr):
            with TestClient(app):
                pass
        client = create.return_value
        sync.assert_called_once_with(
            ("boss@example.com",), client=client
        )
        check.assert_called_once_with(
            ("boss@example.com",), admin=client.auth.admin
        )
        self.assertIn("boss@example.com", stderr.getvalue())

    def test_startup_reports_baked_products_it_seeded_or_repaired(self) -> None:
        settings = replace(
            load_settings(),
            analyst_emails=(),
            supabase_service_key="service-key",
        )
        encoder = object()
        app = create_app(
            settings,
            retriever=self.retriever,
            chat_client=self.llm,
            verifier=self.verifier,
            embedder=encoder,
        )
        stderr = StringIO()
        with patch(
            "app.api.SupabaseRepo", return_value=self.repo
        ), patch(
            "app.api.seed_baked_products",
            return_value=["tabungan-nusantara"],
        ) as seed, patch("supabase.create_client"), patch(
            "app.api.sync_reserved_analyst_emails"
        ), patch(
            "app.api.missing_analyst_accounts", return_value=()
        ), redirect_stderr(stderr):
            with TestClient(app):
                pass
        seed.assert_called_once_with(
            self.repo, settings.content_dir, encoder
        )
        self.assertIn("tabungan-nusantara", stderr.getvalue())

    def test_startup_refuses_to_run_when_the_blocklist_cannot_sync(self) -> None:
        settings = replace(
            load_settings(),
            analyst_emails=("boss@example.com",),
            supabase_service_key="service-key",
        )
        app = create_app(
            settings,
            retriever=self.retriever,
            chat_client=self.llm,
            verifier=self.verifier,
            repo=self.repo,
        )
        with patch("supabase.create_client"), patch(
            "app.api.sync_reserved_analyst_emails",
            side_effect=RuntimeError("boom"),
        ):
            with self.assertRaises(RuntimeError):
                with TestClient(app):
                    pass

    def test_me_requires_a_token(self) -> None:
        self.assertEqual(self.client.get("/api/me").status_code, 401)

    def test_me_rejects_an_unknown_token(self) -> None:
        response = self.client.get("/api/me", headers=self.auth("nope"))
        self.assertEqual(response.status_code, 401)
        self.assertIn("Bearer", response.headers["www-authenticate"])

    def test_me_returns_products_after_auth(self) -> None:
        response = self.client.get("/api/me", headers=self.auth())
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["user"]["email"], "siti@example.com")
        self.assertEqual(body["user"]["name"], "Siti Aminah")
        self.assertIsNone(body["user"]["role"])
        self.assertEqual(len(body["products"]), 1)
        self.assertEqual(body["products"][0]["slug"], "tabungan-nusantara")
        self.assertIn("fiktif", body["disclaimer"])

    def test_me_reports_analyst_role_from_config(self) -> None:
        response = self.client.get(
            "/api/me", headers=self.auth("analyst-token")
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["user"]["role"], "analyst")

    def test_catalog_is_public_and_hides_discontinued_products(self) -> None:
        response = self.client.get("/api/catalog")
        self.assertEqual(response.status_code, 200)
        slugs = [product["slug"] for product in response.json()["products"]]
        self.assertEqual(len(slugs), 14)
        self.assertNotIn("tabungan-nusantara-klasik", slugs)

    def test_catalog_lists_a_product_only_after_publication(self) -> None:
        product = self.repo.create_product(
            slug="produk-draf",
            product="Produk Draf",
            code="BNS-DRF-001",
            category="tabungan",
        )
        self.repo.create_version(
            product_id=product["id"],
            version=1,
            markdown="## Fitur\n- Belum terbit [hal. 1].",
            status="draft",
        )

        slugs = [
            entry["slug"]
            for entry in self.client.get("/api/catalog").json()["products"]
        ]
        self.assertNotIn("produk-draf", slugs)

        self.repo.create_version(
            product_id=product["id"],
            version=2,
            markdown="## Fitur\n- Sudah terbit [hal. 1].",
            status="published",
        )

        slugs = [
            entry["slug"]
            for entry in self.client.get("/api/catalog").json()["products"]
        ]
        self.assertIn("produk-draf", slugs)

    def test_me_lists_discontinued_holdings_from_the_database(self) -> None:
        self.repo.create_product(
            slug="produk-lama",
            product="Produk Lama",
            code="BNS-LMA-001",
            category="tabungan",
            status="discontinued",
        )
        self.repo.add_holding(
            user_id="user-1",
            slug="produk-lama",
            account_no="8000000099",
            opened_at="2026-01-02T00:00:00+00:00",
        )

        response = self.client.get("/api/me", headers=self.auth())
        self.assertEqual(response.status_code, 200, response.text)
        held = next(
            product
            for product in response.json()["products"]
            if product["slug"] == "produk-lama"
        )
        self.assertEqual(held["catalog_status"], "discontinued")

    def test_admin_products_requires_an_analyst(self) -> None:
        self.assertEqual(
            self.client.get("/api/admin/products").status_code, 401
        )
        response = self.client.get("/api/admin/products", headers=self.auth())
        self.assertEqual(response.status_code, 403)

    def test_admin_products_lists_versions_for_an_analyst(self) -> None:
        response = self.client.get(
            "/api/admin/products", headers=self.auth("analyst-token")
        )
        self.assertEqual(response.status_code, 200, response.text)
        products = response.json()["products"]
        self.assertEqual(len(products), 15)
        self.assertTrue(products[0]["versions"])

    def test_admin_delete_product_hides_it_from_the_catalog_and_holdings(
        self,
    ) -> None:
        product = self.repo.get_product("tabungan-nusantara")
        response = self.client.delete(
            f"/api/admin/products/{product['id']}",
            headers=self.auth("analyst-token"),
        )
        self.assertEqual(response.status_code, 204, response.text)
        self.assertIsNone(self.repo.get_product("tabungan-nusantara"))
        self.assertIn("tabungan-nusantara", self.repo.deleted_slugs())

        catalog = self.client.get("/api/catalog").json()["products"]
        self.assertNotIn(
            "tabungan-nusantara", [entry["slug"] for entry in catalog]
        )
        held = self.client.get("/api/me", headers=self.auth()).json()["products"]
        self.assertNotIn(
            "tabungan-nusantara", [entry["slug"] for entry in held]
        )

    def test_admin_delete_product_requires_an_analyst(self) -> None:
        product = self.repo.get_product("tabungan-nusantara")
        path = f"/api/admin/products/{product['id']}"
        self.assertEqual(self.client.delete(path).status_code, 401)
        self.assertEqual(
            self.client.delete(path, headers=self.auth()).status_code, 403
        )

    def test_admin_delete_unknown_product_is_404(self) -> None:
        response = self.client.delete(
            "/api/admin/products/00000000-0000-0000-0000-000000000000",
            headers=self.auth("analyst-token"),
        )
        self.assertEqual(response.status_code, 404, response.text)

    def test_removing_an_email_revokes_access_on_the_next_request(self) -> None:
        response = self.client.get(
            "/api/admin/products", headers=self.auth("analyst-token")
        )
        self.assertEqual(response.status_code, 200, response.text)

        self.app.state.settings = replace(
            self.app.state.settings, analyst_emails=()
        )

        response = self.client.get(
            "/api/admin/products", headers=self.auth("analyst-token")
        )
        self.assertEqual(response.status_code, 403)

    def test_chat_requires_a_token(self) -> None:
        response = self.client.post("/api/chat", json={"question": "Halo"})
        self.assertEqual(response.status_code, 401)

    def test_chat_streams_answer_with_sources(self) -> None:
        response = self.client.post(
            "/api/chat",
            headers=self.auth(),
            json={"question": "Berapa biaya administrasi Tabungan Nusantara?"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            response.headers["content-type"].startswith("text/event-stream")
        )
        events = [
            json.loads(line[len("data: ") :])
            for line in response.text.splitlines()
            if line.startswith("data: ")
        ]
        self.assertEqual(events[0]["type"], "meta")
        self.assertEqual(events[0]["sources"][0]["product"], "Tabungan Nusantara")
        self.assertEqual(
            "".join(e["text"] for e in events if e["type"] == "delta"),
            "Biaya administrasi Rp 5.000 per bulan [1].",
        )
        done = events[-1]
        self.assertEqual(done["type"], "done")
        self.assertTrue(done["citations_valid"])
        self.assertEqual(done["citations"], [1])

    def test_out_of_scope_chat_refuses_without_calling_the_model(self) -> None:
        response = self.client.post(
            "/api/chat",
            headers=self.auth(),
            json={"question": "Berapa saldo rekening saya?"},
        )
        events = [
            json.loads(line[len("data: ") :])
            for line in response.text.splitlines()
            if line.startswith("data: ")
        ]
        self.assertEqual(events[0]["kind"], "refused")
        self.assertEqual(events[0]["sources"], [])
        self.assertEqual(self.llm.messages, [])
        self.assertIn("Mohon maaf", events[-1]["text"])

    def test_gate_failure_streams_unsupported(self) -> None:
        self.retriever.gate_passed = False
        response = self.client.post(
            "/api/chat",
            headers=self.auth(),
            json={"question": "Apa itu produk antah berantah?"},
        )
        events = [
            json.loads(line[len("data: ") :])
            for line in response.text.splitlines()
            if line.startswith("data: ")
        ]
        self.assertEqual(events[0]["kind"], "unsupported")
        self.assertIn("belum tersedia", events[-1]["text"])


if __name__ == "__main__":
    unittest.main()
