# Data sources and label mapping

## Status

The team approved `open-index/open-arxiv` at revision
`2c4a95d5fbe68ec3b156674a412dbfcccb59abe9`, with explicit CC0 and plain CC BY
records only. Records with unknown, arXiv non-exclusive, CC BY-SA, CC BY-NC, or
CC BY-ND terms are excluded. The DVC pipeline also retains its synthetic fixture
for offline contract tests.

## Candidate review

| Candidate | Verified metadata | Fit and caveats |
| --- | --- | --- |
| [Open arXiv](https://huggingface.co/datasets/open-index/open-arxiv), `open-index/open-arxiv` | Dataset card declares CC0 1.0; 2.99M records; fields include `title`, `categories`, `update_date`, and per-record `license`. | Selected for academic titles and category labels. Per-record paper licenses vary, so only explicit CC0 and plain CC BY records are retained. |
| [ArXivHierarchicalClusteringS2S](https://huggingface.co/datasets/mteb/arxiv-clustering-s2s), `mteb/arxiv-clustering-s2s` | Dataset card declares CC0 1.0; 2,048 examples. | Useful only as a small title/clustering smoke-test source: it has many category labels, repeated titles, and is not a suitable supervised training corpus for the planned domain classifier. |
| [ML ArXiv Papers](https://huggingface.co/datasets/CShorten/ML-ArXiv-Papers), `CShorten/ML-ArXiv-Papers` | Dataset card declares AFL-3.0; about 100K records. | The published subset is selected for `cs.LG`, so it does not provide the multiple source domains required for the classifier. |
| [AG News](https://huggingface.co/datasets/fancyzhx/ag_news), `fancyzhx/ag_news` | Hugging Face metadata reports `license: unknown`; records use `text` and one of four labels. | Not approved for use without license clarification; examples are news article text, not a clean title-only corpus. |

## Approved eight-label mapping

The primary arXiv category (the first token in `categories`) is mapped with
these prefixes:

| Prefix | TitleRouter label |
| --- | --- |
| `cs.` | `computer_science` |
| `math.` | `mathematics` |
| `astro-ph`, `cond-mat`, `gr-qc`, `hep-`, `math-ph`, `nlin.`, `nucl-`, `physics.`, `quant-ph` | `physics` |
| `q-bio.` | `biology` |
| `econ.` | `economics` |
| `q-fin.` | `finance` |
| `eess.` | `engineering` |
| `stat.` | `statistics` |

The model uses these eight supported academic subject domains. Other primary
categories are excluded rather than forced into a catch-all label: the approved
Open arXiv records in the selected shards contained no examples for the
previously proposed `other` class. AG News is not selected because its license
is listed as unknown.

## Reproducible handling

- Pin the approved Hugging Face revision and explicit year-shard patterns in
  `params.yaml`.
- Use sampled months from 2024–2025 for the main source and selected 2026
  months as the separate drift set. The file list is pinned in `params.yaml`.
- Prefer chronological splits. If a chronological partition would omit a
  configured class, the pipeline emits a warning and falls back to deterministic
  stratification so all expected labels remain trainable and evaluable.
- The preparation output retains each item's arXiv ID and license for
  attribution and audit.
- Use DVC for data outputs; do not commit downloaded data directly.
- Deduplicate titles before splitting. Use a temporal split when a suitable
  publication/update date is available; otherwise use deterministic
  stratification.
- Keep any drift examples separate from train/validation/test data and document
  their source and license.
