# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**rakuten-shipping** — Automates generation of courier upload files from Rakuten RMS order data.

The company operates two Rakuten stores. Every business day, staff download order detail CSVs and run this tool to generate three courier-specific upload files. Current state: standalone Python scripts run locally on Mac. Target state: fully automated pipeline with Playwright-based RMS login and CSV download.

## Commands

```bash
# Run the main script (must be run from project root so relative paths resolve)
python rakuten_delivery_dtl.py

# Build the Windows .exe for non-technical staff
pyinstaller rakuten_delivery_dtl.spec
# Output: dist/rakuten_delivery_dtl.exe — also manually copy dict_cmpny.json,
# product_dict.json, and template/ into dist/, plus a data/ folder containing
# data_order_dtl.csv, before distributing
```

There are no tests. Manual verification: check row counts in the three output CSVs and inspect `data/err_export.csv` for unresolved rows.

## Data Directory

All per-run input/output CSVs live in `data/` (gitignored — contains customer PII):

- `data/data_order_dtl.csv` — input, exported daily from RMS
- `data/佐川e飛伝_最终上传版.csv`, `data/yamato_最终上传版.csv`, `data/郵便_最终上传版.csv` — outputs
- `data/err_export.csv` — unresolved rows (see Error Output section)

`data/.gitkeep` keeps the empty folder tracked in git so the expected layout exists after a fresh clone.

## Architecture

Two files contain all logic:

- [rakuten_delivery_dtl.py](rakuten_delivery_dtl.py) — entry point. Reads `data/data_order_dtl.csv`, splits rows by courier key, maps columns to each courier's template schema, calls merge helpers, writes three output CSVs to `data/`.
- [merge_tool.py](merge_tool.py) — pure helper functions: field merging (zip/phone/address/name), product number parsing, and order consolidation.

Data flow: CSV → filter by courier → merge fields → `merge_product_columns` (product number + qty) → map to template columns → `merge_unique_order_*` (consolidate multi-item orders) → sort → write CSV.

## Courier Routing

`dict_cmpny.json` maps `配送方法` → courier key. The three keys are `sagawa`, `yamato`, `post`.

| 配送方法 | Key | Output file |
| --- | --- | --- |
| 宅配便 | sagawa | data/佐川e飛伝_最终上传版.csv |
| 小型宅配便 | yamato | data/yamato_最终上传版.csv |
| 追跡可能メール便 | post | data/郵便_最终上传版.csv |

To add a new courier: add the entry to `dict_cmpny.json` and add a processing block in `rakuten_delivery_dtl.py`.

## Product Number Parsing (`merge_product_columns`)

This is the most nuanced logic. `商品番号` format: `barcode[-set_count]`, e.g. `4954835290142-3`.

```text
set_count × order_count = real_qty
"4954835290142-3" + 個数=2  →  "4954835290142-6"
```

- `set_count = 0` → treat as 1
- No `-` suffix → set_count = 1
- **set_count parsing rule**: the suffix after the last `-` is only treated as a set_count when it is 1–3 purely-numeric digits. Longer numeric suffixes (e.g. `decorte- 4971710`) and non-numeric suffixes (e.g. `decorte-tpp`) are treated as part of the barcode, not a set_count.

**Non-standard `商品番号` resolution** (non-13-digit barcode after parsing):

Resolution priority:

1. **`SKU管理番号` auto-resolve** — if `SKU管理番号` is itself a 13-digit number, use it directly. Handles legacy text codes (e.g. `decorte-tpp`) automatically without needing a dict entry.
2. **`product_dict.json` two-key lookup** — nested structure `{barcode: {SKU管理番号: JAN}}`. Fallback for when SKU is a non-numeric variant code (e.g. `sugi-2742-1`).
3. **`data/err_export.csv`** — if neither resolves, log and return empty string for manual handling.

`product_dict.json` example:

```json
{
  "4968027": {
    "sugi-2742-1": "4968027302742",
    "sugi-2575-0": "4968027302575"
  }
}
```

**Adding a new mapping**: look up `原品名2` in `data/err_export.csv` for the barcode (key1), look up `SKU管理番号` from the original CSV for key2, then add `{barcode: {sku: jan}}` to `product_dict.json`.

## Order Consolidation

One order can have multiple CSV rows (one per product). `merge_unique_order_sagawa` and `merge_unique_order_yamato` group by (name, zip, phone) — not order number — and chunk products into `品名2`–`品名5` (Sagawa, max 4 per row) or `品名1`–`品名2` (Yamato, max 2 per row). If a customer has more products than fit in one row, additional rows are generated (same address, overflow products).

Known limitation: cross-courier consolidation is not done — a customer who ordered both a `sagawa` and `yamato` item gets two separate shipment rows.

## Template Column Notes

- Sagawa template has a column named `TranBinh` (not a standard Japanese field name) — this is what holds the recipient name in the Sagawa upload format. Do not rename it; it must match the template exactly.
- Template files are read with `nrows=0` to extract only column names; actual data rows are never read from templates.
- Always call `.str.strip()` on template column names after reading — hidden whitespace causes silent column mismatches.

## Error Output (`data/err_export.csv`)

Unresolvable rows are **appended** (never overwritten) with columns `收件人`, `电话`, `原品名2`. Clear the file manually before each daily batch. The file is written with `header=False`, so if the file does not exist yet, the first run produces a headerless CSV — create it manually or add a header-check before the first `to_csv` call.

## Encoding

- Input: cp932, `errors='replace'` (handles rare emoji in order notes)
- Output courier CSVs: cp932, `errors='replace'`
- Template Excel: UTF-8 via openpyxl

## Future: RMS Automation (Not Yet Implemented)

- Playwright login for both store accounts (credentials from env vars or macOS Keychain — never in source files)
- Download today's unshipped orders from both stores, merge DataFrames before processing
- Auto-compute delivery date: keep customer-specified `お届け日指定`; if blank, use `order_date + courier_lead_days[courier]` from a new `config.json`
