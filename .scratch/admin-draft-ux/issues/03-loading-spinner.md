# 03: In-flight data requests show a spinner

**What to build:** One `Spinner` component marks every request that can take noticeable time: the panel's first Product load, "Muat ulang", open version, preview, publish, save, upload, chat send, and sign-out.

**Blocked by:** None

**Status:** done (b9ed7f1)

- [x] `Spinner` lives in `frontend/src/components/Spinner.tsx` and uses the built-in `animate-spin` utility.
- [x] The admin panel's first Product load shows a spinner instead of "Belum ada produk." while loading.
- [x] "Muat ulang", open, preview, publish, save, and upload show a spinner next to their busy label.
- [x] The chat send button shows a spinner while a question is pending.
- [x] "Keluar" is disabled and reads "Keluar…" while sign-out runs.
- [x] `pnpm build` passes.

## Verification

- `cd frontend && pnpm build`
- Manual: reload the panel, open a version, run preview/publish, save, upload, send a chat message, and sign out; each busy control shows a spinner.
