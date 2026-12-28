# SAP MM purchasing and inventory analytics

[![CI](https://github.com/Kauan-V-Marques/integracao-sap-mm-analytics/actions/workflows/ci.yml/badge.svg)](https://github.com/Kauan-V-Marques/integracao-sap-mm-analytics/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![DuckDB](https://img.shields.io/badge/SQL-DuckDB-yellow)
![License](https://img.shields.io/badge/license-MIT-green)

Analytics for SAP **Materials Management** (MM) data: supplier delivery performance, purchase
lead time, inventory turnover and coverage, ABC/XYZ classification and slow-moving stock. The
pipeline reads extracts shaped like the SAP tables **MARA, MAKT, MARC, MARD, MBEW, T001W, LFA1,
EKKO, EKPO, EKET and MSEG**, checks their quality, loads them into a star schema in DuckDB and
writes a Markdown report with charts.

> **The data is synthetic.** No SAP system was accessed and no real company, supplier or
> material appears here. The table and field names follow the **public SAP table definitions**
> (e.g. `EKPO-MENGE`, `MSEG-BWART`, `MARC-PLIFZ`), and the values are made by a simulation
> written for this project (see [How the data is generated](#how-the-data-is-generated)).

## Skill demonstrated

**SAP** and **SQL** from the résumé, plus production planning (PCP) knowledge: knowing what lives
in each MM table, how they join (PO header → item → schedule line → goods receipt), how movement
types and debit/credit indicators work, and turning that into the KPIs a purchasing or inventory
team reviews every week. Also shows ETL design, data-quality checks and testing SQL against
hand-calculated answers.

## Architecture

```mermaid
flowchart LR
    G[generate.py<br/>day-by-day simulation] --> R[(data/raw/*.csv<br/>MARA MAKT MARC MARD MBEW<br/>T001W LFA1 EKKO EKPO EKET MSEG<br/>all text, SAP formats)]
    R --> L[load_raw<br/>raw_* tables, VARCHAR]
    subgraph DuckDB
        L --> S[01_staging.sql<br/>types, ALPHA zeros, dedup,<br/>deleted records out]
        S --> D[02_dimensions.sql<br/>dim_date, dim_material,<br/>dim_supplier, dim_plant]
        S --> F[03_facts.sql<br/>fact_purchase_item, fact_goods_movement,<br/>fact_inventory_snapshot / _monthly]
        D --> K[04_kpis.sql<br/>KPI views]
        F --> K
    end
    L --> Q[quality.py<br/>27 checks]
    S --> Q
    K --> P[report.py<br/>matplotlib]
    Q --> P
    P --> O[reports/mm_report.md<br/>+ figures/*.png]
```

Star schema:

```mermaid
erDiagram
    dim_supplier ||--o{ fact_purchase_item : supplier_key
    dim_material ||--o{ fact_purchase_item : material_key
    dim_plant ||--o{ fact_purchase_item : plant_key
    dim_date ||--o{ fact_purchase_item : due_date_key
    dim_material ||--o{ fact_goods_movement : material_key
    dim_date ||--o{ fact_goods_movement : date_key
    dim_material ||--o{ fact_inventory_snapshot : material_key
    dim_material ||--o{ fact_inventory_monthly : material_key
```

## Stack

Python 3.11+ · DuckDB (SQL) · pandas · NumPy · matplotlib · pytest · ruff · GitHub Actions

## KPI definitions

Analysis date 2026-11-30, 12 months of history. Thresholds live in `src/sap_mm/config.py`.

| KPI | Definition | SQL |
| --- | --- | --- |
| **On time** | first goods receipt (101) on or before the scheduled date `EKET-EINDT` (+ grace days, default 0) | `fact_purchase_item.on_time` |
| **In full** | net received qty (101 − 122) ≥ 98% of `EKPO-MENGE` | `in_full` |
| **OTIF** | qty received by the scheduled date ≥ 98% of ordered, and still in full afterwards (a later return breaks it). Only lines already due count | `otif`, `kpi_supplier_otif` |
| **Purchase lead time** | `EKKO-BEDAT` → first goods receipt, in days; compared with planned (EINDT − BEDAT). Average, P50, P90 | `kpi_supplier_lead_time` |
| **Inventory turnover** | 12-month consumption value (261 + 201) ÷ average month-end stock value | `kpi_inventory_turnover` |
| **Coverage** | current stock qty ÷ average daily consumption of the last 90 days | `coverage_days` |
| **ABC** | materials sorted by consumption value; A while the cumulative share *before* the item is < 80%, B < 95%, else C | `kpi_abc_xyz` |
| **XYZ** | coefficient of variation of the 12 monthly quantities (zeros included): X ≤ 0.5, Y ≤ 1.0, Z above | `kpi_abc_xyz` |
| **Slow-moving** | stock on hand and no consumption in the last 180 days | `kpi_slow_moving` |

Month-end stock is rebuilt by adding up every movement up to that day. This works because the
history starts with a 561 opening balance; the `stock_reconciliation` check proves that the
movements add up to `MARD`.

## Data-quality checks

`quality.py` runs 27 SQL checks on the raw and staging layers. Each check returns the number of
bad rows and has a severity: **ERROR** stops the report, **WARNING** is handled by the ETL but
reported, **INFO** is counted.

- **Primary keys**: MARA, MARC, MARD, LFA1, EKKO, EKPO, EKET, MSEG
- **Referential integrity**: EKKO→LFA1, EKPO→EKKO, EKPO→MARA, EKPO→EKET, MARC→MARA, MSEG→MARA,
  goods receipts → PO item
- **Domains and formats**: known movement types, S/H sign matches the movement type, quantities
  above zero, valid `YYYYMMDD` dates, schedule date not before order date
- **Completeness**: vendor country, unit of measure, a price for every material/plant
- **Reconciliations**: MARD = sum of movements, MBEW-LBKUM = MARD, EKET-WEMNG = net receipts

The generator injects four problems on purpose, and the checks catch exactly those: one MSEG
line exported twice, two MSEG lines for a material missing from MARA, a vendor without country,
and a deleted PO item (INFO).

## How the data is generated

`generate.py` simulates 12 months for 120 materials in 2 plants with 20 fictional suppliers:

1. Each material gets a type, price, demand level and demand pattern (stable, seasonal or
   lumpy); some stop being used partway through the year, which creates slow-moving stock.
2. Each supplier gets a reliability profile (chance of on-time delivery, maximum delay, fill
   rate). Imports have longer planned lead times.
3. Day by day: consumption is posted (261/201) without letting stock go negative; when stock
   plus open orders falls below the reorder point, a PO is created (EKKO/EKPO/EKET). The
   supplier profile decides when the receipt arrives and whether it is partial (101), and a few
   receipts are partly returned (122).
4. MARD and MBEW are the stock that results from all movements.

Values are written the way an SE16N export looks: everything is text, numbers keep leading zeros,
dates are `YYYYMMDD`, quantities have three decimals. The staging SQL does the typing.

## How to run

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

python -m sap_mm all            # generate -> ETL -> quality checks -> report
# or step by step
python -m sap_mm generate       # data/raw/*.csv
python -m sap_mm etl            # data/warehouse/mm.duckdb (+ quality checks; exit 1 on ERROR)
python -m sap_mm report         # reports/mm_report.md + reports/figures/*.png
```

The DuckDB file can be opened with the DuckDB CLI or any SQL client, e.g.
`SELECT * FROM kpi_supplier_otif;`.

## Results

Full report: [`reports/mm_report.md`](reports/mm_report.md).

| KPI | Value |
| --- | --- |
| PO lines due in the period | 829 |
| Supplier OTIF | 67.2% (target 95%) |
| Average purchase lead time | 19.8 days |
| Stock value | BRL 2.27 M |
| Inventory turnover | 8.7x |
| Slow-moving stock | BRL 95.8 k (4.2% of stock value) |
| A items | 35 of 120 materials, 81% of consumption value |

- OTIF is mostly lost on timing, not quantity (77.0% on time vs 93.5% in full).
- Turnover ranges from 9.6x for packaging to 4.3x for spare parts.

![OTIF by supplier](reports/figures/otif_by_supplier.png)

| | |
| --- | --- |
| ![ABC XYZ](reports/figures/abc_xyz.png) | ![Slow moving](reports/figures/slow_moving.png) |

## Project structure

```text
integracao-sap-mm-analytics/
├── src/sap_mm/
│   ├── config.py           # analysis window, thresholds, movement types
│   ├── generate.py         # synthetic SAP-shaped extracts
│   ├── etl.py              # CSV -> DuckDB, runs the SQL files with parameters
│   ├── sql/                # 01_staging, 02_dimensions, 03_facts, 04_kpis
│   ├── quality.py          # 27 data-quality checks
│   ├── kpis.py             # KPI views as DataFrames
│   ├── report.py           # Markdown report + charts
│   └── cli.py
├── tests/                  # pytest, including a hand-calculated mini dataset
├── reports/                # generated report and figures
├── docs/data_dictionary.md # SAP fields -> staging columns -> star schema
└── .github/workflows/ci.yml
```

## Tests

```bash
ruff check . && ruff format --check .
pytest
```

33 tests. The most important ones use `tests/mini_dataset.py`, a small hand-written extract
(6 PO lines, 12 movements) where every KPI was calculated by hand: on-time / in-full / OTIF per
line (including a partial delivery, a return after receipt, a line not yet due and a deleted
item), lead time, the grace-days parameter, month-end stock, turnover, coverage, ABC/XYZ and
slow-moving. Other tests cover the generator (SAP formats, determinism, injected issues), the
quality checks (a changed stock value or an unknown movement type must be caught), star-schema
integrity on the full dataset, the report and the CLI.

## License

MIT, see [LICENSE](LICENSE).

---

**Resumo (PT-BR):** análise de Compras e Estoque no padrão SAP MM com dados **sintéticos** que
imitam as tabelas MARA, MARC, MARD, MBEW, LFA1, EKKO, EKPO, EKET e MSEG. ETL em Python + SQL no
DuckDB até um modelo estrela, KPIs (OTIF de fornecedor, lead time de compra, giro e cobertura de
estoque, curva ABC/XYZ, estoque sem giro), 27 verificações de qualidade de dados e relatório em
Markdown com gráficos.
