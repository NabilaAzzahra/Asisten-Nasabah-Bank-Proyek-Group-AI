# 02: Product list shows publication state, not only Product Status

**What to build:** The Product sidebar and detail header show whether a Product is served. A Draft-only Product reads **Draf**, not **Aktif**. Badges use Indonesian labels.

**Blocked by:** None

**Status:** done (b9ed7f1)

- [x] A Product with a `published` version shows **Terbit**.
- [x] A Product whose versions are all `draft` shows **Draf**.
- [x] The Product Status badge is shown only when `discontinued` (**Dihentikan**).
- [x] The detail header mirrors the list badges.
- [x] Version badges read Draf, Terbit, Arsip.
- [x] The list meta line appends `· N draf` when the Product has Drafts.
- [x] `pnpm build` passes.

## Verification

- `cd frontend && pnpm build`
- Manual: upload a new Product (Draft only) and check the sidebar shows **Draf**; publish it and check **Terbit**; edit a Product to `discontinued` and check **Dihentikan**.
