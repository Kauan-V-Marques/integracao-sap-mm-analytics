"""Data-quality checks on the raw extracts and the staging layer.

Each check is a SQL query that returns the number of offending rows.

* ``ERROR``   - the KPIs would be wrong; the pipeline should stop.
* ``WARNING`` - the ETL handles it (dedup / exclusion) but someone should fix the source.
* ``INFO``    - expected situations worth counting (e.g. deleted PO items).
"""

from __future__ import annotations

from dataclasses import dataclass

import duckdb
import pandas as pd

ERROR, WARNING, INFO = "ERROR", "WARNING", "INFO"


@dataclass(frozen=True)
class Check:
    name: str
    severity: str
    description: str
    sql: str


def _pk(table: str, cols: str) -> str:
    return (
        f"SELECT count(*) - (SELECT count(*) FROM (SELECT DISTINCT {cols} FROM raw_{table})) "
        f"FROM raw_{table}"
    )


CHECKS: tuple[Check, ...] = (
    # --- primary keys -------------------------------------------------------------
    Check("pk_mara", ERROR, "MARA: one row per MATNR", _pk("mara", "MATNR")),
    Check("pk_marc", ERROR, "MARC: one row per MATNR/WERKS", _pk("marc", "MATNR, WERKS")),
    Check(
        "pk_mard", ERROR, "MARD: one row per MATNR/WERKS/LGORT", _pk("mard", "MATNR, WERKS, LGORT")
    ),
    Check("pk_lfa1", ERROR, "LFA1: one row per LIFNR", _pk("lfa1", "LIFNR")),
    Check("pk_ekko", ERROR, "EKKO: one row per EBELN", _pk("ekko", "EBELN")),
    Check("pk_ekpo", ERROR, "EKPO: one row per EBELN/EBELP", _pk("ekpo", "EBELN, EBELP")),
    Check(
        "pk_eket", ERROR, "EKET: one row per EBELN/EBELP/ETENR", _pk("eket", "EBELN, EBELP, ETENR")
    ),
    Check(
        "pk_mseg",
        WARNING,
        "MSEG: one row per MBLNR/MJAHR/ZEILE (duplicates are dropped)",
        _pk("mseg", "MBLNR, MJAHR, ZEILE"),
    ),
    # --- referential integrity ----------------------------------------------------
    Check(
        "fk_ekko_lfa1",
        ERROR,
        "EKKO-LIFNR exists in LFA1",
        "SELECT count(*) FROM raw_ekko h ANTI JOIN raw_lfa1 v ON v.LIFNR = h.LIFNR",
    ),
    Check(
        "fk_ekpo_ekko",
        ERROR,
        "EKPO-EBELN exists in EKKO",
        "SELECT count(*) FROM raw_ekpo i ANTI JOIN raw_ekko h ON h.EBELN = i.EBELN",
    ),
    Check(
        "fk_ekpo_mara",
        ERROR,
        "EKPO-MATNR exists in MARA",
        "SELECT count(*) FROM raw_ekpo i ANTI JOIN raw_mara m ON m.MATNR = i.MATNR",
    ),
    Check(
        "fk_eket_ekpo",
        ERROR,
        "every EKPO item has a schedule line (EKET)",
        "SELECT count(*) FROM raw_ekpo i ANTI JOIN raw_eket e "
        "ON e.EBELN = i.EBELN AND e.EBELP = i.EBELP",
    ),
    Check(
        "fk_marc_mara",
        ERROR,
        "MARC-MATNR exists in MARA",
        "SELECT count(*) FROM raw_marc c ANTI JOIN raw_mara m ON m.MATNR = c.MATNR",
    ),
    Check(
        "fk_mseg_mara",
        WARNING,
        "MSEG-MATNR exists in MARA (orphans are excluded)",
        "SELECT count(*) FROM raw_mseg g ANTI JOIN raw_mara m ON m.MATNR = g.MATNR",
    ),
    Check(
        "fk_mseg_ekpo",
        ERROR,
        "GR/return lines (101/122) point to an existing PO item",
        "SELECT count(*) FROM raw_mseg g WHERE g.BWART IN ('101','122') AND NOT EXISTS "
        "(SELECT 1 FROM raw_ekpo i WHERE i.EBELN = g.EBELN AND i.EBELP = g.EBELP)",
    ),
    # --- domains and formats ------------------------------------------------------
    Check(
        "domain_bwart",
        ERROR,
        "MSEG-BWART is a known movement type",
        "SELECT count(*) FROM raw_mseg WHERE BWART NOT IN ('101','122','201','261','561')",
    ),
    Check(
        "domain_shkzg",
        ERROR,
        "MSEG-SHKZG matches the movement type (S receipt / H issue)",
        "SELECT count(*) FROM raw_mseg WHERE (BWART IN ('101','561') AND SHKZG <> 'S') "
        "OR (BWART IN ('122','201','261') AND SHKZG <> 'H')",
    ),
    Check(
        "positive_quantities",
        ERROR,
        "MSEG/EKPO quantities are > 0",
        "SELECT (SELECT count(*) FROM raw_mseg WHERE TRY_CAST(MENGE AS DOUBLE) IS NULL "
        "OR CAST(MENGE AS DOUBLE) <= 0) + (SELECT count(*) FROM raw_ekpo "
        "WHERE TRY_CAST(MENGE AS DOUBLE) IS NULL OR CAST(MENGE AS DOUBLE) <= 0)",
    ),
    Check(
        "valid_dates",
        ERROR,
        "BUDAT_MKPF / BEDAT / EINDT are valid YYYYMMDD dates",
        "SELECT (SELECT count(*) FROM raw_mseg WHERE try_strptime(BUDAT_MKPF, '%Y%m%d') IS NULL)"
        " + (SELECT count(*) FROM raw_ekko WHERE try_strptime(BEDAT, '%Y%m%d') IS NULL)"
        " + (SELECT count(*) FROM raw_eket WHERE try_strptime(EINDT, '%Y%m%d') IS NULL)",
    ),
    Check(
        "schedule_after_order",
        WARNING,
        "EKET-EINDT is not before EKKO-BEDAT",
        "SELECT count(*) FROM stg_schedule_line s JOIN stg_po_header h USING (po_number) "
        "JOIN stg_po_item i USING (po_number, po_item) WHERE s.delivery_date < h.order_date",
    ),
    # --- completeness -------------------------------------------------------------
    Check(
        "lfa1_country",
        WARNING,
        "LFA1-LAND1 is filled",
        "SELECT count(*) FROM raw_lfa1 WHERE COALESCE(trim(LAND1), '') = ''",
    ),
    Check(
        "mara_uom",
        ERROR,
        "MARA-MEINS is filled",
        "SELECT count(*) FROM raw_mara WHERE COALESCE(trim(MEINS), '') = ''",
    ),
    Check(
        "mbew_price",
        ERROR,
        "MBEW has a price > 0 for every MARC material/plant",
        "SELECT count(*) FROM stg_material_plant mp LEFT JOIN stg_valuation v "
        "ON v.material = mp.material AND v.plant = mp.plant "
        "WHERE v.unit_price IS NULL OR v.unit_price <= 0",
    ),
    Check(
        "deleted_po_items",
        INFO,
        "EKPO items flagged for deletion (LOEKZ = 'L'), excluded",
        "SELECT count(*) FROM raw_ekpo WHERE COALESCE(trim(LOEKZ), '') = 'L'",
    ),
    # --- reconciliations ----------------------------------------------------------
    Check(
        "stock_reconciliation",
        ERROR,
        "MARD stock = sum of all movements per material/plant/storage location",
        "SELECT count(*) FROM stg_stock s FULL JOIN ("
        "  SELECT material, plant, storage_location, sum(signed_qty) AS qty "
        "  FROM stg_goods_movement GROUP BY ALL) g "
        "USING (material, plant, storage_location) "
        # Movements without a MARD row count as a difference too, except those of
        # materials missing from MARA, which fk_mseg_mara already reports.
        "WHERE (s.plant IS NOT NULL OR material IN (SELECT ltrim(MATNR, '0') FROM raw_mara)) "
        "AND abs(COALESCE(g.qty, 0) - COALESCE(s.unrestricted_qty "
        "+ s.quality_inspection_qty + s.blocked_qty, 0)) > 0.001",
    ),
    Check(
        "valuation_reconciliation",
        ERROR,
        "MBEW-LBKUM = MARD total per material/plant",
        "SELECT count(*) FROM stg_valuation v JOIN (SELECT material, plant, "
        "sum(unrestricted_qty + quality_inspection_qty + blocked_qty) AS qty "
        "FROM stg_stock GROUP BY ALL) s USING (material, plant) "
        "WHERE abs(v.valuated_qty - s.qty) > 0.001",
    ),
    Check(
        "eket_received_qty",
        WARNING,
        "EKET-WEMNG = net goods receipts (101 - 122)",
        "SELECT count(*) FROM stg_schedule_line e JOIN stg_po_item i USING (po_number, po_item)"
        " LEFT JOIN (SELECT po_number, po_item, sum(signed_qty) AS qty FROM stg_goods_movement"
        " WHERE movement_type IN ('101','122') GROUP BY ALL) g USING (po_number, po_item)"
        " WHERE abs(e.received_qty_sap - COALESCE(g.qty, 0)) > 0.001",
    ),
)


def run_checks(con: duckdb.DuckDBPyConnection, checks: tuple[Check, ...] = CHECKS) -> pd.DataFrame:
    rows = []
    for c in checks:
        failed = int(con.execute(c.sql).fetchone()[0])
        status = "INFO" if c.severity == INFO else "PASS" if failed == 0 else "FAIL"
        rows.append(
            {
                "check": c.name,
                "severity": c.severity,
                "status": status,
                "rows": failed,
                "description": c.description,
            }
        )
    return pd.DataFrame(rows)


def blocking_failures(results: pd.DataFrame) -> pd.DataFrame:
    return results[(results["severity"] == ERROR) & (results["status"] == "FAIL")]
