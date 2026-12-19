# 01: Publishing a Draft reports progress and confirmation

**What to build:** Publishing and previewing keep the Analyst on the tab where the button was pressed, show a spinner and "…" label on that button, and ask for confirmation in a modal dialog. The panel switches to the **Draf** tab only when the result is in, and the gate panel is the single place a failed publish explains itself.

**Blocked by:** None

**Status:** done (b9ed7f1)

- [x] Publish and preview no longer switch to the **Draf** tab before the request resolves.
- [x] The running publish/preview button shows a spinner and "Memublikasikan…"/"Mempratinjau…".
- [x] Publishing asks for confirmation in a modal dialog shaped like "Hapus produk".
- [x] Discarding unsaved Draft edits uses the same dialog instead of `window.confirm`.
- [x] The **Draf** card has a **Publikasikan draf** button while the Draft status is `draft`.
- [x] A failed publish with `questions`/`contract_errors` shows only the gate panel, with no duplicate banner.
- [x] A successful publish reports "Versi N kini tayang di chat." and refreshes the version list.
- [x] `pnpm build` passes.

## Verification

- `cd frontend && pnpm build`
- Manual: publish a Draft from both the version row and the **Draf** card; check the confirmation dialog, the spinner, the tab switch after the result, and both success and failure messages.
