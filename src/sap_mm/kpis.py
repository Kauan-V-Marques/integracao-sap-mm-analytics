"""Thin Python accessors for the KPI views (DataFrames for the report and tests)."""

from __future__ import annotations

import duckdb
import pandas as pd

KPI_VIEWS = (
    "kpi_overview",
    "kpi_supplier_otif",
    "kpi_otif_monthly",
    "kpi_supplier_lead_time",
    "kpi_inventory_turnover",
    "kpi_inventory_turnover_by_type",
    "kpi_abc_xyz",
    "kpi_slow_moving",
)


def fetch(con: duckdb.DuckDBPyConnection, view: str) -> pd.DataFrame:
    if view not in KPI_VIEWS:
        raise ValueError(f"unknown KPI view: {view}")
    return con.execute(f"SELECT * FROM {view}").df()


def overview(con: duckdb.DuckDBPyConnection) -> dict:
    return fetch(con, "kpi_overview").iloc[0].to_dict()


def abc_xyz_matrix(con: duckdb.DuckDBPyConnection, metric: str = "count") -> pd.DataFrame:
    """3x3 matrix (rows A/B/C, columns X/Y/Z) of material counts or annual value."""
    df = fetch(con, "kpi_abc_xyz")
    values = "material_key" if metric == "count" else "annual_value"
    agg = "count" if metric == "count" else "sum"
    matrix = df.pivot_table(
        index="abc_class", columns="xyz_class", values=values, aggfunc=agg, fill_value=0
    )
    return matrix.reindex(index=["A", "B", "C"], columns=["X", "Y", "Z"], fill_value=0)
