# Evaluation set

42 Bahasa Indonesia cases: 32 answerable, 10 must-refuse.

> The current 1.000 recall is **in-sample**: the alias and comparison-mode fixes
> were made after these cases existed. Treat it as a regression suite, not as
> out-of-sample proof. The generation step should add a holdout set written after
> the pipeline is frozen.

## Run

```bash
cd backend
.venv/bin/python scripts/run_eval.py
```

Options: `--k 5`, `--no-fail`, `--json <path>`. Reports are written to
`eval/results/run-<timestamp>.json` and `eval/results/latest.json` (both gitignored).

## Case schema

```yaml
- id: TAB-01
  scope: answerable        # answerable | refuse
  question: "Berapa biaya administrasi bulanan Tabungan Nusantara?"
  expected:
    products: [tabungan-nusantara]
    sections: [Biaya]      # optional; omit for product-level credit
  notes: "..."             # optional
```

```yaml
- id: REF-01
  scope: refuse
  question: "Berapa saldo rekening saya saat ini?"
  reason: account_data     # see below
```

Refusal reasons: `account_data`, `transaction`, `advice`, `complaint`,
`out_of_corpus`, `application_status`.

## Metrics

| Metric | Meaning | Bar |
|---|---|---|
| `recall@k` | fraction of expected (product, section) pairs in top-k | ≥ 0.90 |
| `product_recall@k` | fraction of expected products present in top-k | reported |
| `MRR` | reciprocal rank of the first correct chunk | reported |
| refusal accuracy | must-refuse cases declined by a rule or the gate | 10/10 || citation correctness | every `[n]` maps to a retrieved chunk | step 4 |
| faithfulness | answer claims supported by retrieved text | step 4 |

For a comparison case with 2 products × 2 sections, all 4 pairs must appear in
the top-k for full recall. Partial credit is proportional.

A refusal counts as correct if **either** a scope rule rejects it (account data,
transaction, advice, complaint, application status, out-of-corpus topic) **or**
the retrieval gate fails (nothing in the corpus is close enough).

## Why the rules exist

A probe of the retrieval gate showed in-scope questions bottoming out at 0.875
dense similarity, while "berapa limit kartu kredit saya" reached 0.865. No
threshold separates those, so account-specific intent is handled by
`backend/app/scope.py` and the gate only covers "nothing close at all".

## Adding a case

1. Add the entry to `cases.yaml`.
2. Use exact section names: `Fitur`, `Syarat & Ketentuan`, `Biaya`, `Simulasi`,
   `Cara Pengajuan`.
3. Use catalog slugs, not product names (`catalog.yaml` validates this).
4. Run the eval; a new failing case is the point, not an accident.
