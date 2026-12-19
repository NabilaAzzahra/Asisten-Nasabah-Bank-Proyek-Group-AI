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
from app.chunking import REQUIRED_SECTIONS, parse_front_matter  # noqa: E402
from app.config import REPO_ROOT, load_settings  # noqa: E402
from app.ingestion import (  # noqa: E402
    assemble_markdown,
    extract_pdf,
    preview_chunks,
    validate_draft,
)
from fakes import FakeRepo  # noqa: E402
from test_api import (  # noqa: E402
    ANALYST,
    USER,
    FakeRetriever,
    FakeStreamClient,
    FakeVerifier,
)

METADATA = {
    "product": "Tabungan Baru",
    "slug": "tabungan-baru",
    "code": "BNS-TAB-999",
    "category": "tabungan",
}

CITED_BODY = """## Fitur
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

MISSING_SIMULASI = CITED_BODY.replace(
    "## Simulasi\n- Saldo Rp 1.000.000 mendapat bunga 0,25% per tahun [hal. 1].\n\n",
    "",
)

PDF_LINES = [
    "Tabungan Baru",
    "Fitur: setoran awal Rp 100.000",
    "Syarat & Ketentuan: usia minimal 17 tahun",
    "Biaya: administrasi Rp 5.000 per bulan",
    "Simulasi: saldo Rp 1.000.000, bunga 0,25% per tahun",
    "Cara Pengajuan: aplikasi Nusa Mobile",
]


def build_pdf(pages: list[list[str]]) -> bytes:
    """A minimal text PDF, so the extractor test needs no binary fixture."""
    count = len(pages)
    font_id = 3 + 2 * count
    objects: dict[int, bytes] = {}
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    kids = " ".join(f"{3 + 2 * index} 0 R" for index in range(count))
    objects[2] = (
        f"<< /Type /Pages /Kids [{kids}] /Count {count} >>".encode()
    )
    for index, lines in enumerate(pages):
        page_id = 3 + 2 * index
        content_id = 4 + 2 * index
        objects[page_id] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> "
            f"/Contents {content_id} 0 R >>"
        ).encode()
        ops = ["BT", "/F1 12 Tf", "14 TL", "72 720 Td"]
        ops += [f"({line}) Tj T*" for line in lines]
        ops.append("ET")
        stream = "\n".join(ops).encode("latin-1")
        objects[content_id] = (
            b"<< /Length "
            + str(len(stream)).encode()
            + b" >>\nstream\n"
            + stream
            + b"\nendstream"
        )
    objects[font_id] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"

    out = bytearray(b"%PDF-1.4\n")
    offsets: dict[int, int] = {}
    for object_id in range(1, font_id + 1):
        offsets[object_id] = len(out)
        out += f"{object_id} 0 obj\n".encode()
        out += objects[object_id] + b"\nendobj\n"
    xref_at = len(out)
    out += f"xref\n0 {font_id + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for object_id in range(1, font_id + 1):
        out += f"{offsets[object_id]:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {font_id + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_at}\n%%EOF\n"
    ).encode()
    return bytes(out)


class ExtractionTest(unittest.TestCase):
    def test_reads_each_page(self) -> None:
        document = extract_pdf(build_pdf([PDF_LINES, ["Halaman dua"]]))
        self.assertEqual(document.page_count, 2)
        self.assertIn("Simulasi", document.pages[0].text)
        self.assertIn("Halaman dua", document.pages[1].text)
        self.assertIn("HALAMAN 1", document.prompt())


class ValidationTest(unittest.TestCase):
    def test_clean_draft_has_no_violations(self) -> None:
        markdown = assemble_markdown(METADATA, CITED_BODY)
        self.assertEqual(validate_draft(markdown, "tabungan-baru"), [])

    def test_uncited_number_names_its_section(self) -> None:
        body = CITED_BODY.replace("Rp 100.000 [hal. 1]", "Rp 100.000")
        errors = validate_draft(assemble_markdown(METADATA, body), "tabungan-baru")
        self.assertEqual([error["code"] for error in errors], ["uncited_number"])
        self.assertEqual(errors[0]["section"], "Fitur")
        self.assertEqual(errors[0]["numbers"], ["100.000"])

    def test_missing_simulasi_is_one_structural_error(self) -> None:
        errors = validate_draft(
            assemble_markdown(METADATA, MISSING_SIMULASI), "tabungan-baru"
        )
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["code"], "structure")
        self.assertIn("Simulasi", errors[0]["message"])

    def test_metadata_cannot_break_the_front_matter(self) -> None:
        markdown = assemble_markdown(
            {**METADATA, "product": 'Tabungan "X"\nstatus: "active'}, CITED_BODY
        )
        fields, _ = parse_front_matter(markdown)
        # The newline is gone, so it cannot inject a second `status` line.
        self.assertEqual(fields["status"], "active")
        self.assertIn("status:", fields["product"])
        self.assertEqual(validate_draft(markdown, "tabungan-baru"), [])

    def test_preview_lists_the_five_chunks(self) -> None:
        chunks = preview_chunks(
            assemble_markdown(METADATA, CITED_BODY), "tabungan-baru"
        )
        self.assertEqual(
            [chunk["section"] for chunk in chunks], list(REQUIRED_SECTIONS)
        )


class FakeDraftWriter:
    def __init__(self, body: str) -> None:
        self.body = body
        self.calls: list[tuple[int, str]] = []

    def write(self, document, product: str) -> str:
        self.calls.append((document.page_count, product))
        return self.body


class FakeDocumentStore:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    def put(self, path: str, data: bytes) -> None:
        self.files[path] = data


class AdminUploadTest(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = FakeRepo(REPO_ROOT / "content")
        self.verifier = FakeVerifier()
        self.verifier.identities["analyst-token"] = ANALYST
        self.verifier.identities["user-token"] = USER
        self.store = FakeDocumentStore()
        self.pdf = build_pdf([PDF_LINES])

    def client(self, body: str) -> TestClient:
        app = create_app(
            replace(
                load_settings(),
                analyst_emails=(ANALYST.email,),
                supabase_service_key="",
            ),
            retriever=FakeRetriever(),
            chat_client=FakeStreamClient(),
            verifier=self.verifier,
            repo=self.repo,
            draft_writer=FakeDraftWriter(body),
            document_store=self.store,
            extractor=extract_pdf,
        )
        client = TestClient(app)
        client.__enter__()
        self.addCleanup(client.__exit__, None, None, None)
        return client

    def upload(self, client: TestClient, token: str = "analyst-token"):
        return client.post(
            "/api/admin/documents",
            headers={"Authorization": f"Bearer {token}"},
            files={"file": ("produk.pdf", self.pdf, "application/pdf")},
            data={
                "product": "Tabungan Baru",
                "slug": "tabungan-baru",
                "code": "BNS-TAB-999",
                "category": "tabungan",
            },
        )

    def test_upload_creates_a_clean_draft(self) -> None:
        client = self.client(CITED_BODY)
        response = self.upload(client)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["status"], "draft")
        self.assertEqual(body["contract_errors"], [])
        self.assertTrue(body["source_document_id"])
        self.assertEqual(body["citations"], [1])
        self.assertEqual(
            [chunk["section"] for chunk in body["chunks"]],
            list(REQUIRED_SECTIONS),
        )
        product = self.repo.get_product("tabungan-baru")
        self.assertIsNotNone(product)
        self.assertEqual(len(self.repo.list_versions(product["id"])), 1)
        self.assertEqual(len(self.store.files), 1)

    def test_citation_beyond_the_pdf_is_a_violation(self) -> None:
        client = self.client(CITED_BODY.replace("[hal. 1]", "[hal. 99]"))
        response = self.upload(client)
        self.assertEqual(response.status_code, 200, response.text)
        errors = response.json()["contract_errors"]
        self.assertTrue(errors)
        self.assertEqual({error["code"] for error in errors}, {"invalid_citation"})
        self.assertEqual(errors[0]["pages"], [99])

    def test_unknown_status_is_rejected(self) -> None:
        client = self.client(CITED_BODY)
        response = client.post(
            "/api/admin/documents",
            headers={"Authorization": "Bearer analyst-token"},
            files={"file": ("produk.pdf", self.pdf, "application/pdf")},
            data={
                "product": "Tabungan Baru",
                "slug": "tabungan-baru",
                "code": "BNS-TAB-999",
                "category": "tabungan",
                "status": "draft",
            },
        )
        self.assertEqual(response.status_code, 400, response.text)

    def test_upload_without_simulasi_reports_exactly_that_violation(self) -> None:
        client = self.client(MISSING_SIMULASI)
        response = self.upload(client)
        self.assertEqual(response.status_code, 200, response.text)
        errors = response.json()["contract_errors"]
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["code"], "structure")
        self.assertIn("Simulasi", errors[0]["message"])

    def test_upload_requires_an_analyst(self) -> None:
        client = self.client(CITED_BODY)
        self.assertEqual(self.upload(client, "user-token").status_code, 403)
        self.assertEqual(
            client.post("/api/admin/documents").status_code, 401
        )

    def test_reupload_reuses_the_source_document(self) -> None:
        client = self.client(CITED_BODY)
        self.assertEqual(self.upload(client).status_code, 200)
        self.assertEqual(self.upload(client).status_code, 200)
        product = self.repo.get_product("tabungan-baru")
        self.assertEqual(len(self.repo.list_versions(product["id"])), 2)
        self.assertEqual(len(self.store.files), 1)

    def test_upload_rejects_a_deleted_slug(self) -> None:
        product = self.repo.create_product(
            slug="tabungan-baru",
            product="Tabungan Baru",
            code="BNS-TAB-999",
            category="tabungan",
        )
        self.repo.remove_product(product["id"])

        client = self.client(CITED_BODY)
        response = self.upload(client)
        self.assertEqual(response.status_code, 409, response.text)
        self.assertIsNone(self.repo.get_product("tabungan-baru"))

    def test_upload_rejects_a_duplicate_code(self) -> None:
        self.repo.create_product(
            slug="kode-terpakai",
            product="Kode Terpakai",
            code="bns-tab-999",
            category="tabungan",
        )

        client = self.client(CITED_BODY)
        response = self.upload(client)
        self.assertEqual(response.status_code, 409, response.text)
        self.assertIn("BNS-TAB-999", response.text)
        self.assertIsNone(self.repo.get_product("tabungan-baru"))

    def test_update_revalidates_the_markdown(self) -> None:
        body = CITED_BODY.replace("Rp 100.000 [hal. 1]", "Rp 100.000")
        client = self.client(CITED_BODY)
        version_id = self.upload(client).json()["id"]

        response = client.put(
            f"/api/admin/versions/{version_id}",
            headers={"Authorization": "Bearer analyst-token"},
            json={"markdown": assemble_markdown(METADATA, body)},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(
            [error["code"] for error in response.json()["contract_errors"]],
            ["uncited_number"],
        )

        fetched = client.get(
            f"/api/admin/versions/{version_id}",
            headers={"Authorization": "Bearer analyst-token"},
        )
        self.assertEqual(fetched.status_code, 200, fetched.text)
        self.assertEqual(
            [error["code"] for error in fetched.json()["contract_errors"]],
            ["uncited_number"],
        )


if __name__ == "__main__":
    unittest.main()
