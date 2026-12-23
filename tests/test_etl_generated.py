import pandas as pd
import pytest

from sap_mm.etl import table_counts
from sap_mm.kpis import abc_xyz_matrix, fetch, overview


def test_star_schema_counts(generated_con, generated_tables):
    counts = table_counts(generated_con)
    assert counts["dim_material"] == 120
    assert counts["dim_supplier"] == 20
    assert counts["dim_plant"] == 2
    # duplicate dropped and 2 orphan lines excluded
    assert counts["fact_goods_movement"] == len(generated_tables["MSEG"]) - 3
    # deleted item excluded
    assert counts["fact_purchase_item"] == len(generated_tables["EKPO"]) - 1
    assert counts["fact_inventory_monthly"] == counts["fact_inventory_snapshot"] * 12


def test_keys_have_no_leading_zeros(generated_con):
    bad = generated_con.execute(
        "SELECT count(*) FROM fact_purchase_item "
        "WHERE material_key LIKE '0%' OR supplier_key LIKE '0%'"
    ).fetchone()[0]
    assert bad == 0


def test_every_fact_row_joins_its_dimensions(generated_con):
    orphans = generated_con.execute(
        """
        SELECT count(*) FROM fact_purchase_item f
        LEFT JOIN dim_supplier s USING (supplier_key)
        LEFT JOIN dim_material m USING (material_key)
        LEFT JOIN dim_plant p USING (plant_key)
        LEFT JOIN dim_date d ON d.date_key = f.due_date_key
        WHERE s.supplier_key IS NULL OR m.material_key IS NULL
           OR p.plant_key IS NULL OR d.date_key IS NULL
        """
    ).fetchone()[0]
    assert orphans == 0


def test_month_end_stock_matches_mard_at_analysis_date(generated_con):
    diff = generated_con.execute(
        """
        SELECT max(abs(m.stock_qty - s.qty)) FROM fact_inventory_monthly m
        JOIN (SELECT material_key, plant_key, sum(total_qty) qty
              FROM fact_inventory_snapshot GROUP BY ALL) s USING (material_key, plant_key)
        WHERE m.year_month = '2026-11'
        """
    ).fetchone()[0]
    assert diff == pytest.approx(0, abs=1e-6)


def test_kpis_are_in_range(generated_con):
    ov = overview(generated_con)
    assert 0.4 < ov["otif_rate"] < 0.95
    assert 5 < ov["avg_lead_days"] < 60
    assert ov["turnover"] > 1
    assert 0 < ov["slow_moving_share"] < 0.3
    otif = fetch(generated_con, "kpi_supplier_otif")
    assert otif["otif_rate"].between(0, 1).all()
    assert (otif["lines_otif"] <= otif["lines_on_time"]).all()
    assert (otif["lines_otif"] <= otif["lines_in_full"]).all()


def test_abc_xyz_shape(generated_con):
    abc = fetch(generated_con, "kpi_abc_xyz")
    assert set(abc["abc_class"]) == {"A", "B", "C"}
    a_value = abc.loc[abc.abc_class == "A", "value_share"].sum()
    assert 0.8 <= a_value < 0.9  # A covers at least 80% and stops right after
    counts = abc_xyz_matrix(generated_con)
    assert counts.to_numpy().sum() == 120
    assert list(counts.index) == ["A", "B", "C"]


def test_slow_moving_respects_threshold(generated_con):
    slow = fetch(generated_con, "kpi_slow_moving")
    assert len(slow) > 0
    known = slow.dropna(subset=["days_since_last_issue"])
    assert (known["days_since_last_issue"] > 180).all()
    assert (slow["stock_qty"] > 0).all()


def test_otif_monthly_covers_twelve_months(generated_con):
    m = fetch(generated_con, "kpi_otif_monthly")
    assert len(m) == 12
    assert m["year_month"].iloc[0] == "2025-12"
    assert isinstance(m, pd.DataFrame)


def test_unknown_view_rejected(generated_con):
    with pytest.raises(ValueError):
        fetch(generated_con, "dim_material; DROP TABLE x")
