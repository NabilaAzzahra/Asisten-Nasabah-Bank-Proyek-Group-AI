# Bank Nusantara Mandiri RAG

This context owns the fictional BNS product corpus, how it is published, and how it is retrieved to answer customer questions.

## Language

**Product**:
A fictional BNS offering described by exactly one **Product Page**.
_Avoid_: item, SKU, plan

**Product Status**:
Whether a **Product** is `active` or `discontinued` (Aktif, Dihentikan). It is independent of whether a **Product Version** is served.
_Avoid_: publication state, draft, live

**Product Page**:
The document describing one **Product** as five **Sections**.
_Avoid_: article, doc

**Section**:
One of the five fixed parts of a **Product Page**: Fitur, Syarat & Ketentuan, Biaya, Simulasi, Cara Pengajuan.
_Avoid_: heading, block

**Product Version**:
One stored **Product Page** for a **Product**, with status `draft`, `published`, or `archived`. At most one **Product Version** is served per **Product** at a time.
_Avoid_: revision, snapshot

**Chunk**:
The unit of retrieval: one **Section** of one **Product Page**, carrying that **Product**'s metadata. Its id is product-scoped: `<slug>::<section-slug>` (for example `tabungan-nusantara::syarat-ketentuan`). A table is never split across **Chunks**.
_Avoid_: passage, fragment

**Content Contract**:
The rules a **Product Page** must satisfy — required front matter, the five **Sections**, and numbers traceable to a **Source Document**.
_Avoid_: schema, template

**Source Document**:
The fictional PDF an **Analyst** uploads as raw material for a **Draft**; it is never served to users.
_Avoid_: brochure, upload, file

**Draft**:
A **Product Version** with status `draft`, produced from a **Source Document** and editable by an **Analyst**. A **Draft** is invisible to retrieval.
_Avoid_: candidate

**Publication**:
The act of making a **Product Version** the served version of its **Product**. A **Publication** requires the **Content Contract** to pass and every stored eval case to meet both conditions: its expected **Chunk** appears within the chat top-k, and the question passes the **Retrieval Gate**. Each **Publication** appends a history row; only one per **Product** is served at a time. Rollback is a **Publication** of an archived version.
_Avoid_: release, deploy, going live

**Publication State**:
Whether a **Product** currently has a served **Product Version**: Terbit when one is `published`, Draf when only **Drafts** exist.
_Avoid_: status, active, live

**User**:
A person with an auth account. A **User** can chat; an **Analyst** can also publish.
_Avoid_: customer, nasabah, account holder

**Analyst**:
A **User** whose verified email is listed in `ANALYST_EMAILS`. An **Analyst** can upload, edit, preview and publish **Drafts**. Every other **User** can only chat.
_Avoid_: admin, editor, operator

**Catalog**:
The served list of **Products**, read from the database. `content/catalog.yaml` is seed input that defines the baked products, not the served list.
_Avoid_: manifest, index

**Baked Product**:
One of the 15 **Products** imported from `content/products/*.md`. The markdown and `catalog.yaml` are seed input; the database holds the served version.
_Avoid_: seed product, legacy product

**Retrieval Gate**:
The similarity threshold that rejects a question when no **Chunk** is close enough. Distinct from **Scope Refusal**, which runs first and is deterministic. A **Publication** also uses the gate as one of its two per-case conditions.
_Avoid_: cutoff, filter, guard

**Scope Refusal**:
A refusal decided by rules before retrieval — account data, transaction, advice, complaint, out-of-corpus, application status.
_Avoid_: blocklist, classifier

**Discontinued Product**:
A **Product** whose status is `discontinued`. Questions about it are answered with the status, not with its features.
_Avoid_: legacy, retired product

**Deleted Product**:
A **Product** removed from the **Catalog** and from retrieval. Its **Product Versions** and **Chunks** are gone, so questions about it are refused like out-of-corpus questions, and its slug is retired. Distinct from a **Discontinued Product**, which is still answered with its status. Not a Deleted Product: a **Draft** that was never published.
_Avoid_: archived product, inactive product, removed product

**Holding**:
A **Product** a **User** holds in the demo, carrying an **Account Number** and an opened date. A **Discontinued Product** keeps its **Holding**.
_Avoid_: rekening, akun produk, subscription

**Account Number**:
The fictional number attached to a **Holding**; only its last four digits are shown. It is generated at signup and is not a real bank account.
_Avoid_: nomor rekening, account ID

**Starter Product**:
One of the three **Products** every new **User** holds after signup: Tabungan Nusantara, Kartu Kredit Nusantara Gold, and Deposito Nusantara 6 Bulan.
_Avoid_: contoh produk, seed product

**Popular Question**:
A curated example question attached to a held **Product**. Its popularity is fictional; it is not measured or tracked.
_Avoid_: starter question, FAQ

**Release**:
A merge of `develop` into `main`, making a set of changes the stable version of the repository. A **Release** ships code, not a **Product Page**; it is not a **Publication**.
_Avoid_: deploy, publish, promotion

**Deploy**:
Applying `main` to the VPS: Portainer rebuilds the stack from the repository and Cloudflare Tunnel keeps serving it. A **Deploy** changes the application, not the served **Product Versions**; it is not a **Publication**.
_Avoid_: release, publish, going live
