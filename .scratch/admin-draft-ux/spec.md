# Analyst panel: publish feedback, product labels, load indicators

## Problem

1. Publishing a Draft has no visible progress. `publish()` switches to the **Draf** tab before the request starts, so the "Memublikasikan…" state on the version row disappears and the **Draf** tab shows a stale Draft for the tens of seconds that validation, embedding, eval cases, and the smoke check take. There is no confirmation before publishing, and a successful publish reports only "Versi N dipublikasikan."
2. The Product list badges the Product status (`active`), not whether the Product is served. A Product whose only Product Version is a Draft shows `ACTIVE` while it is absent from the Catalog and chat. Version badges render raw enums (`draft`, `published`, `archived`).
3. No data fetch shows a spinner: the panel's first Product load, "Muat ulang", opening a version, preview, publish, save, upload, chat send, and sign-out all change at most a text label, and the first Product load shows "Belum ada produk." while it is still loading.

## Decisions

- **Publikasikan draf** also lives in the **Draf** card, so an Analyst can publish the Draft they are reading without returning to the version list.
- Pressing publish or preview keeps the Analyst on the **Produk** tab; the button shows a spinner and "Memublikasikan…"/"Mempratinjau…". The panel switches to **Draf** only when the result is in, because that is where the gate result lives.
- Every confirmation uses a modal dialog with the same shell as "Hapus produk", not `window.confirm`: discarding unsaved edits and publishing. The publish dialog states that validation, embedding, eval cases, and the smoke check run on the request.
- A publish failure whose detail carries `questions`/`contract_errors` renders only in the gate panel; no duplicate banner. A transport or conflict failure keeps the banner.
- A successful publish reports "Versi N kini tayang di chat."
- The Product list shows the **Product Status** badge only when it is `discontinued`, plus a publication badge derived from the versions: `published` version present → **Terbit**, otherwise any version → **Draf**. The detail header mirrors it. Badges render Indonesian labels: Aktif, Dihentikan, Draf, Terbit, Arsip.
- The list meta line appends `· N draf` when the Product has Drafts.
- One `Spinner` component marks in-flight requests. It does not replace the existing text labels; it is added next to them.
- "Daftar produk" means the Analyst panel's Product sidebar. The chat sidebar lists held Products, where a Draft-only Product never appears.

## Flow

1. An Analyst opens the **Draf** tab of a Draft and presses **Publikasikan draf**, or presses **Publikasikan** on the version row. A dialog asks for confirmation.
2. While the request runs, the button that started it shows a spinner and stays disabled. The panel does not switch tabs.
3. On success the panel shows the **Draf** tab with the gate result, the refreshed version list, and "Versi N kini tayang di chat."
4. On failure the panel shows the **Draf** tab with the failing eval cases and contract errors in the gate panel, or the error banner when the response has no gate detail.
5. Every Product row shows **Terbit** when served, **Draf** when it only has Drafts, and **Dihentikan** when discontinued.

## Acceptance

- Publishing and previewing keep the current tab until the result arrives; the running button shows a spinner and "…" text.
- Publishing asks for confirmation in a modal dialog; discarding unsaved edits uses the same dialog.
- A successful publish shows "Versi N kini tayang di chat." and the gate result in the **Draf** tab.
- A failed publish shows its failing cases once, in the gate panel.
- A Draft-only Product shows **Draf** in the list and is not labelled **Aktif**.
- Version badges read Draf, Terbit, Arsip.
- A Product with drafts shows `· N draf` in its meta line.
- First Product load, reload, open, preview, publish, save, upload, chat send, and sign-out show a spinner while in flight.
- `pnpm build` passes and `./scripts/frontend-smoke.sh` passes.

## Out of scope

Backend changes; percent progress for publish; optimistic updates; conversion of the delete dialog to the generic confirmation; URL deep links.
