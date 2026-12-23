-- =============================================================================
-- 02_dimensions.sql - conformed dimensions of the star schema
-- =============================================================================

CREATE OR REPLACE TABLE dim_date AS
WITH bounds AS (
    SELECT
        least(
            (SELECT min(order_date) FROM stg_po_header),
            (SELECT min(posting_date) FROM stg_goods_movement),
            getvariable('period_start')
        ) AS first_day,
        greatest(
            (SELECT max(delivery_date) FROM stg_schedule_line),
            (SELECT max(posting_date) FROM stg_goods_movement),
            getvariable('analysis_date')
        ) AS last_day
),
days AS (
    SELECT unnest(generate_series(first_day, last_day, INTERVAL 1 DAY))::DATE AS date_value
    FROM bounds
)
SELECT
    CAST(strftime(date_value, '%Y%m%d') AS INTEGER) AS date_key,
    date_value                                      AS "date",
    year(date_value)                                AS "year",
    quarter(date_value)                             AS "quarter",
    month(date_value)                               AS "month",
    strftime(date_value, '%Y-%m')                   AS year_month,
    strftime(date_value, '%b')                      AS month_name,
    weekofyear(date_value)                          AS iso_week,
    isodow(date_value) >= 6                         AS is_weekend,
    date_value = last_day(date_value)               AS is_month_end
FROM days;

CREATE OR REPLACE TABLE dim_plant AS
SELECT plant AS plant_key, plant_name, city, country
FROM stg_plant;

CREATE OR REPLACE TABLE dim_supplier AS
SELECT
    supplier                          AS supplier_key,
    supplier_name,
    COALESCE(country, 'UNKNOWN')      AS country,
    city,
    account_group,
    COALESCE(country, '') NOT IN ('BR', '') AS is_import,
    is_blocked
FROM stg_supplier;

CREATE OR REPLACE TABLE dim_material AS
SELECT
    m.material                        AS material_key,
    m.description,
    m.material_type,
    CASE m.material_type
        WHEN 'ROH'  THEN 'Raw material'
        WHEN 'VERP' THEN 'Packaging'
        WHEN 'HIBE' THEN 'Operating supplies'
        WHEN 'ERSA' THEN 'Spare parts'
        ELSE 'Other'
    END                               AS material_type_text,
    m.material_group,
    m.base_uom,
    m.created_on
FROM stg_material AS m;
