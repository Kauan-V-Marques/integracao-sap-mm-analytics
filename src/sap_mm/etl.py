"""ETL: raw SAP CSV extracts -> DuckDB staging -> star schema -> KPI views."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from importlib import resources
from pathlib import Path

import duckdb

from . import config
from .config import RAW_TABLES

SQL_FILES = ("01_staging.sql", "02_dimensions.sql", "03_facts.sql", "04_kpis.sql")
STAR_TABLES = (
    "dim_date",
    "dim_plant",
    "dim_supplier",
    "dim_material",
    "fact_goods_movement",
    "fact_purchase_item",
    "fact_inventory_snapshot",
    "fact_inventory_monthly",
)


@dataclass(frozen=True)
class EtlParams:
    analysis_date: date = config.ANALYSIS_DATE
    period_start: date = config.PERIOD_START
    in_full_tolerance: float = config.IN_FULL_TOLERANCE
    grace_days: int = config.ON_TIME_GRACE_DAYS
    slow_moving_days: int = config.SLOW_MOVING_DAYS
    abc_a: float = config.ABC_A_LIMIT
    abc_b: float = config.ABC_B_LIMIT
    xyz_x: float = config.XYZ_X_LIMIT
    xyz_y: float = config.XYZ_Y_LIMIT


def read_sql(name: str) -> str:
    return resources.files("sap_mm").joinpath("sql", name).read_text(encoding="utf-8")


def set_params(con: duckdb.DuckDBPyConnection, params: EtlParams) -> None:
    con.execute(f"SET VARIABLE analysis_date = DATE '{params.analysis_date.isoformat()}'")
    con.execute(f"SET VARIABLE period_start = DATE '{params.period_start.isoformat()}'")
    con.execute(f"SET VARIABLE in_full_tolerance = {float(params.in_full_tolerance)}")
    con.execute(f"SET VARIABLE grace_days = {int(params.grace_days)}")
    con.execute(f"SET VARIABLE slow_moving_days = {int(params.slow_moving_days)}")
    for name in ("abc_a", "abc_b", "xyz_x", "xyz_y"):
        con.execute(f"SET VARIABLE {name} = {float(getattr(params, name))}")


def load_raw(con: duckdb.DuckDBPyConnection, raw_dir: str | Path) -> dict[str, int]:
    """Load every ``<TABLE>.csv`` as ``raw_<table>`` with all columns as VARCHAR.

    Reading everything as text keeps leading zeros (MATNR, LIFNR, EBELP) and
    leaves typing to the staging SQL, as a real SAP landing zone would.
    """
    raw_dir = Path(raw_dir)
    counts = {}
    for table in RAW_TABLES:
        path = raw_dir / f"{table}.csv"
        if not path.exists():
            raise FileNotFoundError(f"missing extract: {path}")
        con.execute(
            f"CREATE OR REPLACE TABLE raw_{table.lower()} AS "
            "SELECT * FROM read_csv(?, header = true, all_varchar = true)",
            [str(path)],
        )
        counts[table] = con.execute(f"SELECT count(*) FROM raw_{table.lower()}").fetchone()[0]
    return counts


def transform(con: duckdb.DuckDBPyConnection, params: EtlParams | None = None) -> None:
    set_params(con, params or EtlParams())
    for name in SQL_FILES:
        con.execute(read_sql(name))


def run_etl(
    raw_dir: str | Path, db_path: str | Path = ":memory:", params: EtlParams | None = None
) -> duckdb.DuckDBPyConnection:
    """Run the whole pipeline and return the open connection."""
    if db_path != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        Path(db_path).unlink(missing_ok=True)
    con = duckdb.connect(str(db_path))
    load_raw(con, raw_dir)
    transform(con, params)
    return con


def table_counts(con: duckdb.DuckDBPyConnection) -> dict[str, int]:
    return {t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in STAR_TABLES}
