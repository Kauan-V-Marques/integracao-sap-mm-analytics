# Data dictionary

The raw extracts use the field names of the standard SAP tables, as published in SAP's
public documentation. Only the fields used by the pipeline are included, and **all values are
synthetic**. Staging column names (right) are what the SQL uses after typing and cleaning.

## Master data

| Table | Field | Meaning | Staging column |
| --- | --- | --- | --- |
| T001W | WERKS / NAME1 / ORT01 / LAND1 | plant, name, city, country | `stg_plant.*` |
| MARA | MATNR | material number (18 digits, leading zeros) | `material` (zeros removed) |
| MARA | MTART | material type: ROH raw, VERP packaging, HIBE operating supplies, ERSA spare part | `material_type` |
| MARA | MATKL / MEINS | material group / base unit of measure | `material_group` / `base_uom` |
| MARA | ERSDA / LVORM | created on / deletion flag | `created_on` / filter |
| MAKT | MAKTX (SPRAS = E) | material description | `description` |
| MARC | PLIFZ | planned delivery time in days | `planned_delivery_days` |
| MARC | MINBE / EISBE / BSTMI | reorder point / safety stock / minimum lot size | `reorder_point` / `safety_stock` / `min_lot_size` |
| MARC | DISMM / DISPO / BESKZ | MRP type / MRP controller / procurement type | `mrp_type` / ... |
| MARD | LGORT | storage location | `storage_location` |
| MARD | LABST / INSME / SPEME | unrestricted / quality inspection / blocked stock | `*_qty` |
| MBEW | VPRSV, VERPR, STPRS, PEINH | price control (S standard, V moving average), prices, price unit | `unit_price` |
| MBEW | LBKUM / SALK3 | total valuated stock / its value | `valuated_qty` / `valuated_amount` |
| LFA1 | LIFNR / NAME1 / LAND1 / ORT01 | vendor number, name, country, city | `stg_supplier.*` |
| LFA1 | KTOKK / SPERR | account group / posting block | `account_group` / `is_blocked` |

## Purchasing

| Table | Field | Meaning | Staging column |
| --- | --- | --- | --- |
| EKKO | EBELN | purchasing document number | `po_number` |
| EKKO | BSART / LIFNR / EKORG / EKGRP | PO type (NB standard) / vendor / purchasing org / group | ... |
| EKKO | BEDAT | document (order) date | `order_date` |
| EKPO | EBELP | item number (00010, 00020, ...) | `po_item` (integer) |
| EKPO | MENGE / NETPR / PEINH / NETWR | ordered qty / net price / price unit / net value | `ordered_qty` / `net_price` / `net_value` |
| EKPO | LOEKZ | deletion indicator (`L` = deleted, excluded) | filter |
| EKPO | ELIKZ | delivery completed | `delivery_completed` |
| EKET | ETENR / EINDT | schedule line / scheduled delivery date | `schedule_line` / `delivery_date` |
| EKET | WEMNG | quantity of goods received | `received_qty_sap` |

## Inventory movements

| Table | Field | Meaning | Staging column |
| --- | --- | --- | --- |
| MSEG | MBLNR / MJAHR / ZEILE | material document / year / line (primary key) | `material_doc*` |
| MSEG | BWART | movement type: 101 GR for PO, 122 return to vendor, 201 issue to cost center, 261 issue to production order, 561 initial stock entry | `movement_type` |
| MSEG | SHKZG | debit/credit: S receipt, H issue | `signed_qty` sign |
| MSEG | MENGE / DMBTR | quantity / amount in local currency | `quantity` / `amount` |
| MSEG | EBELN / EBELP / LIFNR | PO reference and vendor (for 101/122) | `po_number` / `po_item` / `supplier` |
| MSEG | BUDAT_MKPF | posting date (header field copied to MSEG in newer releases) | `posting_date` |

## Star schema

| Table | Grain | Main measures |
| --- | --- | --- |
| `dim_date` | day | year, quarter, month, ISO week, month-end flag |
| `dim_material` | material | type, group, unit, description |
| `dim_supplier` | vendor | country (`UNKNOWN` when LAND1 is blank), import flag |
| `dim_plant` | plant | name, city |
| `fact_purchase_item` | PO item | ordered/received qty, dates, lead time, delay, on-time / in-full / OTIF flags |
| `fact_goods_movement` | material document line | signed qty and value, movement category |
| `fact_inventory_snapshot` | material / plant / storage location | stock qty and value (MARD x MBEW price) |
| `fact_inventory_monthly` | material / plant / month-end | stock rebuilt from cumulative movements |
