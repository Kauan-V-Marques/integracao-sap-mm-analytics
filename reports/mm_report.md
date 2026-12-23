# SAP MM purchasing and inventory report

Analysis date **2026-11-30** (12 months from 2025-12-01). **Synthetic data**: tables shaped like SAP MM (MARA, MARC, MARD, MBEW, LFA1, EKKO, EKPO, EKET, MSEG); every value is invented.
Regenerate with `python -m sap_mm all`.

## Headline KPIs

| KPI | Value |
| --- | --- |
| PO lines due in the period | 829 |
| Supplier OTIF | 67.2% (target 95%) |
| Average purchase lead time | 19.8 days |
| Purchase order value | BRL 20,270,473 |
| Stock value (MARD x MBEW price) | BRL 2,271,156 |
| Inventory turnover (12 months) | 8.7x |
| Slow-moving stock | BRL 95,770 (4.2% of stock value) |
| A items | 35 of 120 materials, 81% of consumption value |

## Key findings

- OTIF is **67.2%** against a 95% target. On-time rate 77.0% vs in-full rate 93.5%: most misses are about timing, not quantity.
- Lowest OTIF: Tau Bearings GmbH (30%, 20 lines), Pi Papelao Ltda (39%, 67 lines), Teta Eletrica S.A. (50%, 36 lines).
- 14 material/plant combinations hold slow-moving stock worth BRL 95,770; by value, the largest share is HIBE (operating supplies).
- Turnover is highest for VERP (9.6x, 38 days of inventory) and lowest for ERSA (4.3x, 84 days).

## Data quality

27 checks, 3 failed, **0 blocking**. The failures are the problems injected on purpose by the generator; the ETL drops the duplicate MSEG line and excludes the orphan material lines.

| check | severity | status | rows | description |
| --- | --- | --- | --- | --- |
| pk_mara | ERROR | PASS | 0 | MARA: one row per MATNR |
| pk_marc | ERROR | PASS | 0 | MARC: one row per MATNR/WERKS |
| pk_mard | ERROR | PASS | 0 | MARD: one row per MATNR/WERKS/LGORT |
| pk_lfa1 | ERROR | PASS | 0 | LFA1: one row per LIFNR |
| pk_ekko | ERROR | PASS | 0 | EKKO: one row per EBELN |
| pk_ekpo | ERROR | PASS | 0 | EKPO: one row per EBELN/EBELP |
| pk_eket | ERROR | PASS | 0 | EKET: one row per EBELN/EBELP/ETENR |
| pk_mseg | WARNING | FAIL | 1 | MSEG: one row per MBLNR/MJAHR/ZEILE (duplicates are dropped) |
| fk_ekko_lfa1 | ERROR | PASS | 0 | EKKO-LIFNR exists in LFA1 |
| fk_ekpo_ekko | ERROR | PASS | 0 | EKPO-EBELN exists in EKKO |
| fk_ekpo_mara | ERROR | PASS | 0 | EKPO-MATNR exists in MARA |
| fk_eket_ekpo | ERROR | PASS | 0 | every EKPO item has a schedule line (EKET) |
| fk_marc_mara | ERROR | PASS | 0 | MARC-MATNR exists in MARA |
| fk_mseg_mara | WARNING | FAIL | 2 | MSEG-MATNR exists in MARA (orphans are excluded) |
| fk_mseg_ekpo | ERROR | PASS | 0 | GR/return lines (101/122) point to an existing PO item |
| domain_bwart | ERROR | PASS | 0 | MSEG-BWART is a known movement type |
| domain_shkzg | ERROR | PASS | 0 | MSEG-SHKZG matches the movement type (S receipt / H issue) |
| positive_quantities | ERROR | PASS | 0 | MSEG/EKPO quantities are > 0 |
| valid_dates | ERROR | PASS | 0 | BUDAT_MKPF / BEDAT / EINDT are valid YYYYMMDD dates |
| schedule_after_order | WARNING | PASS | 0 | EKET-EINDT is not before EKKO-BEDAT |
| lfa1_country | WARNING | FAIL | 1 | LFA1-LAND1 is filled |
| mara_uom | ERROR | PASS | 0 | MARA-MEINS is filled |
| mbew_price | ERROR | PASS | 0 | MBEW has a price > 0 for every MARC material/plant |
| deleted_po_items | INFO | INFO | 1 | EKPO items flagged for deletion (LOEKZ = 'L'), excluded |
| stock_reconciliation | ERROR | PASS | 0 | MARD stock = sum of all movements per material/plant/storage location |
| valuation_reconciliation | ERROR | PASS | 0 | MBEW-LBKUM = MARD total per material/plant |
| eket_received_qty | WARNING | PASS | 0 | EKET-WEMNG = net goods receipts (101 - 122) |

## Supplier OTIF

![OTIF by supplier](figures/otif_by_supplier.png)

![OTIF by month](figures/otif_monthly.png)

| supplier_name | country | lines_due | on_time_rate | in_full_rate | otif_rate | avg_days_late_when_late |
| --- | --- | --- | --- | --- | --- | --- |
| Tau Bearings GmbH | DE | 20 | 50.0% | 95.0% | 30.0% | 3.3 |
| Pi Papelao Ltda | BR | 67 | 55.2% | 82.1% | 38.8% | 5.1 |
| Teta Eletrica S.A. | BR | 36 | 63.9% | 94.4% | 50.0% | 6.2 |
| Gama Embalagens Ltda | BR | 59 | 67.8% | 93.2% | 54.2% | 8.9 |
| Rho Tech GmbH | DE | 60 | 70.0% | 91.7% | 58.3% | 8.8 |
| Iota Rolamentos Ltda | BR | 21 | 76.2% | 95.2% | 61.9% | 8.2 |
| Beta Polimeros S.A. | BR | 45 | 68.9% | 95.6% | 62.2% | 5.1 |
| Epsilon Aco S.A. | BR | 40 | 70.0% | 92.5% | 62.5% | 12.4 |
| Mu Suprimentos Ltda | BR | 47 | 80.8% | 91.5% | 68.1% | 2.7 |
| Nu Automacao Ltda | BR | 44 | 75.0% | 90.9% | 68.2% | 6.4 |
| Eta Plasticos Ltda | BR | 14 | 92.9% | 100.0% | 71.4% | 8.0 |
| Alfa Metais Ltda | BR | 92 | 82.6% | 93.5% | 71.7% | 9.4 |
| Lambda Aluminio S.A. | BR | 72 | 79.2% | 95.8% | 73.6% | 6.1 |
| Zeta Industrial Ltda | UNKNOWN | 16 | 81.2% | 93.8% | 75.0% | 3.0 |
| Sigma Parts Co. | CN | 37 | 83.8% | 94.6% | 78.4% | 6.8 |
| Omicron Pecas Ltda | BR | 20 | 90.0% | 100.0% | 80.0% | 1.5 |
| Upsilon Supply Inc. | US | 52 | 96.2% | 96.2% | 88.5% | 3.5 |
| Xi Resinas S.A. | BR | 62 | 95.2% | 98.4% | 91.9% | 3.7 |
| Kappa Logistica Ltda | BR | 25 | 92.0% | 96.0% | 92.0% | 1.5 |

## Purchase lead time

![Lead time](figures/lead_time.png)

| supplier_name | received_lines | planned_lead_days | avg_lead_days | p50_lead_days | p90_lead_days | avg_deviation_days |
| --- | --- | --- | --- | --- | --- | --- |
| Epsilon Aco S.A. | 39 | 9.6 | 11.7 | 8.0 | 24.2 | 2.1 |
| Gama Embalagens Ltda | 59 | 15.0 | 16.9 | 16.0 | 27.2 | 1.9 |
| Pi Papelao Ltda | 67 | 11.0 | 12.5 | 12.0 | 19.0 | 1.5 |
| Rho Tech GmbH | 59 | 44.6 | 46.1 | 47.0 | 55.6 | 1.5 |
| Teta Eletrica S.A. | 36 | 12.8 | 14.1 | 15.0 | 22.5 | 1.3 |
| Iota Rolamentos Ltda | 21 | 13.3 | 14.2 | 15.0 | 24.0 | 0.9 |
| Tau Bearings GmbH | 20 | 44.0 | 44.6 | 47.0 | 54.0 | 0.7 |
| Alfa Metais Ltda | 92 | 12.6 | 13.2 | 12.0 | 20.0 | 0.6 |
| Beta Polimeros S.A. | 46 | 13.7 | 14.2 | 14.0 | 21.0 | 0.5 |
| Nu Automacao Ltda | 44 | 14.6 | 14.8 | 14.0 | 23.0 | 0.2 |
| Lambda Aluminio S.A. | 72 | 10.0 | 10.3 | 10.0 | 16.0 | 0.2 |
| Eta Plasticos Ltda | 14 | 8.1 | 7.6 | 7.0 | 9.7 | -0.4 |
| Sigma Parts Co. | 37 | 61.4 | 61.0 | 65.0 | 68.0 | -0.4 |
| Mu Suprimentos Ltda | 47 | 13.2 | 12.3 | 13.0 | 20.0 | -0.9 |
| Zeta Industrial Ltda | 16 | 15.0 | 13.9 | 13.0 | 17.5 | -1.1 |
| Omicron Pecas Ltda | 21 | 8.1 | 6.8 | 7.0 | 8.0 | -1.3 |
| Kappa Logistica Ltda | 25 | 16.0 | 14.7 | 16.0 | 17.6 | -1.3 |
| Xi Resinas S.A. | 62 | 13.4 | 12.1 | 13.0 | 18.0 | -1.3 |
| Upsilon Supply Inc. | 53 | 39.5 | 37.8 | 38.0 | 41.0 | -1.6 |

## Inventory turnover and coverage

| material_type | material_plants | stock_value | consumption_value_12m | turnover | days_of_inventory |
| --- | --- | --- | --- | --- | --- |
| VERP | 28 | 635,145.88 | 5,937,488.16 | 9.63 | 38.00 |
| ROH | 49 | 1,393,339.81 | 12,525,366.65 | 8.88 | 41.00 |
| HIBE | 30 | 113,040.03 | 823,033.35 | 7.07 | 52.00 |
| ERSA | 39 | 129,630.67 | 622,069.37 | 4.33 | 84.00 |

## ABC / XYZ classification

![ABC XYZ](figures/abc_xyz.png)

Top 10 materials by consumption value:

| material_key | description | material_type | annual_value | cum_share | cv | abc_class | xyz_class |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 100061 | Stretch film roll Y91 | VERP | 1,516,271.240 | 0.076 | 0.206 | A | X |
| 100076 | Carton box B60 | VERP | 1,069,341.590 | 0.130 | 0.362 | A | X |
| 100115 | Nylon granules U70 | ROH | 787,265.720 | 0.169 | 0.394 | A | X |
| 100108 | Steel sheet P65 | ROH | 779,316.700 | 0.209 | 0.112 | A | X |
| 100057 | Wood pallet U28 | VERP | 726,215.300 | 0.245 | 0.101 | A | X |
| 100099 | Aluminium profile L70 | ROH | 708,932.950 | 0.281 | 0.113 | A | X |
| 100019 | Steel bar W15 | ROH | 658,675.590 | 0.314 | 0.091 | A | X |
| 100064 | Aluminium profile M55 | ROH | 586,270.500 | 0.343 | 0.387 | A | X |
| 100029 | Wood pallet G24 | VERP | 550,309.470 | 0.371 | 0.331 | A | X |
| 100051 | Nylon granules G73 | ROH | 519,683.340 | 0.397 | 0.167 | A | X |

## Slow-moving stock

![Slow-moving](figures/slow_moving.png)

| material_key | description | plant_key | stock_qty | stock_value | last_issue_date | days_since_last_issue |
| --- | --- | --- | --- | --- | --- | --- |
| 100068 | Fuse W18 | 2000 | 86.0 | 33,914.1 | 2026-03-20 | 255 |
| 100095 | Stretch film roll K74 | 1000 | 1,595.0 | 18,406.3 |  | <NA> |
| 100102 | Aluminium profile Z45 | 1000 | 589.0 | 12,298.3 | 2026-03-13 | 262 |
| 100107 | Seal kit J10 | 1000 | 10.0 | 8,284.9 | 2026-03-23 | 252 |
| 100116 | Aluminium ingot L70 | 2000 | 603.0 | 7,543.5 | 2026-03-13 | 262 |
| 100116 | Aluminium ingot L70 | 1000 | 308.0 | 3,853.1 | 2026-03-13 | 262 |
| 100103 | Seal kit G92 | 1000 | 13.0 | 2,719.2 | 2025-12-22 | 343 |
| 100049 | Bearing T36 | 1000 | 15.0 | 2,543.1 | 2026-04-02 | 242 |
| 100066 | Fuse V51 | 2000 | 45.0 | 2,200.9 | 2025-12-15 | 350 |
| 100008 | Contactor Z61 | 1000 | 15.0 | 1,211.1 | 2026-02-27 | 276 |

## Star schema row counts

| table | rows |
| --- | --- |
| dim_date | 423 |
| dim_plant | 2 |
| dim_supplier | 20 |
| dim_material | 120 |
| fact_goods_movement | 8629 |
| fact_purchase_item | 873 |
| fact_inventory_snapshot | 146 |
| fact_inventory_monthly | 1752 |
