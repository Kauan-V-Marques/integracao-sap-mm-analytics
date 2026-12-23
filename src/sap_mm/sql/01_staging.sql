-- =============================================================================
-- 01_staging.sql
-- Raw SAP extracts (all VARCHAR, loaded as raw_<table>) -> typed staging tables.
--   * leading zeros removed from MATNR / LIFNR (ALPHA conversion)
--   * YYYYMMDD text -> DATE, quantities/amounts -> DOUBLE
--   * blank flags normalised (an empty CSV field may arrive as NULL or '')
--   * deleted records (LVORM / LOEKZ) and duplicate keys removed
-- =============================================================================

CREATE OR REPLACE TABLE stg_plant AS
SELECT
    WERKS AS plant,
    NAME1 AS plant_name,
    ORT01 AS city,
    LAND1 AS country
FROM raw_t001w;

CREATE OR REPLACE TABLE stg_material AS
SELECT
    ltrim(m.MATNR, '0')                          AS material,
    m.MTART                                      AS material_type,
    m.MATKL                                      AS material_group,
    m.MEINS                                      AS base_uom,
    try_strptime(m.ERSDA, '%Y%m%d')::DATE        AS created_on,
    COALESCE(t.MAKTX, '(no description)')        AS description
FROM raw_mara AS m
LEFT JOIN raw_makt AS t
       ON t.MATNR = m.MATNR AND t.SPRAS = 'E'
WHERE COALESCE(trim(m.LVORM), '') = ''
QUALIFY row_number() OVER (PARTITION BY m.MATNR ORDER BY m.ERSDA) = 1;

CREATE OR REPLACE TABLE stg_material_plant AS
SELECT
    ltrim(MATNR, '0')            AS material,
    WERKS                        AS plant,
    DISMM                        AS mrp_type,
    DISPO                        AS mrp_controller,
    BESKZ                        AS procurement_type,
    CAST(PLIFZ AS INTEGER)       AS planned_delivery_days,
    CAST(MINBE AS DOUBLE)        AS reorder_point,
    CAST(EISBE AS DOUBLE)        AS safety_stock,
    CAST(BSTMI AS DOUBLE)        AS min_lot_size
FROM raw_marc
WHERE COALESCE(trim(LVORM), '') = ''
QUALIFY row_number() OVER (PARTITION BY MATNR, WERKS ORDER BY MATNR) = 1;

-- Price per base unit: standard price for price control S, moving average for V.
CREATE OR REPLACE TABLE stg_valuation AS
SELECT
    ltrim(MATNR, '0')            AS material,
    BWKEY                        AS plant,
    VPRSV                        AS price_control,
    CASE VPRSV WHEN 'S' THEN CAST(STPRS AS DOUBLE) ELSE CAST(VERPR AS DOUBLE) END
        / NULLIF(CAST(PEINH AS DOUBLE), 0) AS unit_price,
    CAST(LBKUM AS DOUBLE)        AS valuated_qty,
    CAST(SALK3 AS DOUBLE)        AS valuated_amount
FROM raw_mbew;

CREATE OR REPLACE TABLE stg_stock AS
SELECT
    ltrim(MATNR, '0')            AS material,
    WERKS                        AS plant,
    LGORT                        AS storage_location,
    CAST(LABST AS DOUBLE)        AS unrestricted_qty,
    CAST(INSME AS DOUBLE)        AS quality_inspection_qty,
    CAST(SPEME AS DOUBLE)        AS blocked_qty
FROM raw_mard;

CREATE OR REPLACE TABLE stg_supplier AS
SELECT
    ltrim(LIFNR, '0')                     AS supplier,
    NAME1                                 AS supplier_name,
    NULLIF(trim(COALESCE(LAND1, '')), '') AS country,
    ORT01                                 AS city,
    KTOKK                                 AS account_group,
    try_strptime(ERDAT, '%Y%m%d')::DATE   AS created_on,
    COALESCE(trim(SPERR), '') <> ''       AS is_blocked
FROM raw_lfa1
QUALIFY row_number() OVER (PARTITION BY LIFNR ORDER BY ERDAT) = 1;

CREATE OR REPLACE TABLE stg_po_header AS
SELECT
    EBELN                                 AS po_number,
    BUKRS                                 AS company_code,
    BSART                                 AS po_type,
    ltrim(LIFNR, '0')                     AS supplier,
    EKORG                                 AS purchasing_org,
    EKGRP                                 AS purchasing_group,
    try_strptime(BEDAT, '%Y%m%d')::DATE   AS order_date,
    WAERS                                 AS currency
FROM raw_ekko
QUALIFY row_number() OVER (PARTITION BY EBELN ORDER BY BEDAT) = 1;

-- Deleted items (LOEKZ = 'L') never count in purchasing KPIs.
CREATE OR REPLACE TABLE stg_po_item AS
SELECT
    EBELN                                              AS po_number,
    CAST(EBELP AS INTEGER)                             AS po_item,
    ltrim(MATNR, '0')                                  AS material,
    WERKS                                              AS plant,
    LGORT                                              AS storage_location,
    CAST(MENGE AS DOUBLE)                              AS ordered_qty,
    MEINS                                              AS order_uom,
    CAST(NETPR AS DOUBLE) / NULLIF(CAST(PEINH AS DOUBLE), 0) AS net_price,
    CAST(NETWR AS DOUBLE)                              AS net_value,
    COALESCE(trim(ELIKZ), '') = 'X'                    AS delivery_completed
FROM raw_ekpo
WHERE COALESCE(trim(LOEKZ), '') = ''
QUALIFY row_number() OVER (PARTITION BY EBELN, EBELP ORDER BY EBELN) = 1;

CREATE OR REPLACE TABLE stg_schedule_line AS
SELECT
    EBELN                                 AS po_number,
    CAST(EBELP AS INTEGER)                AS po_item,
    CAST(ETENR AS INTEGER)                AS schedule_line,
    try_strptime(EINDT, '%Y%m%d')::DATE   AS delivery_date,
    CAST(MENGE AS DOUBLE)                 AS scheduled_qty,
    CAST(WEMNG AS DOUBLE)                 AS received_qty_sap
FROM raw_eket;

-- One row per material document line; exact duplicates of the key are dropped.
CREATE OR REPLACE TABLE stg_goods_movement AS
SELECT
    MBLNR                                          AS material_doc,
    CAST(MJAHR AS INTEGER)                         AS material_doc_year,
    CAST(ZEILE AS INTEGER)                         AS material_doc_item,
    BWART                                          AS movement_type,
    ltrim(MATNR, '0')                              AS material,
    WERKS                                          AS plant,
    LGORT                                          AS storage_location,
    NULLIF(ltrim(COALESCE(LIFNR, ''), '0'), '')    AS supplier,
    NULLIF(trim(COALESCE(EBELN, '')), '')          AS po_number,
    TRY_CAST(NULLIF(trim(COALESCE(EBELP, '')), '') AS INTEGER) AS po_item,
    CAST(MENGE AS DOUBLE)                          AS quantity,
    MEINS                                          AS uom,
    CAST(DMBTR AS DOUBLE)                          AS amount,
    SHKZG                                          AS debit_credit,
    try_strptime(BUDAT_MKPF, '%Y%m%d')::DATE       AS posting_date,
    CASE SHKZG WHEN 'S' THEN 1 ELSE -1 END * CAST(MENGE AS DOUBLE) AS signed_qty,
    CASE SHKZG WHEN 'S' THEN 1 ELSE -1 END * CAST(DMBTR AS DOUBLE) AS signed_amount
FROM raw_mseg
QUALIFY row_number() OVER (PARTITION BY MBLNR, MJAHR, ZEILE ORDER BY BUDAT_MKPF) = 1;
