"""KPI logic checked against the hand-computed answers in mini_dataset.py."""

from datetime import date

import pytest

from sap_mm.etl import EtlParams, run_etl
from sap_mm.kpis import fetch, overview


def items(con):
    df = con.execute("SELECT * FROM fact_purchase_item ORDER BY po_number, po_item").df()
    return df.set_index("po_number")


def test_deleted_item_is_excluded(mini_con):
    df = items(mini_con)
    assert len(df) == 6
    assert (df.loc["4500000001", "po_item"] == 10).all()


def test_otif_flags_per_line(mini_con):
    df = items(mini_con)
    expected = {
        # po: (is_due, on_time, in_full, otif)
        "4500000001": (True, True, True, True),
        "4500000002": (True, False, True, False),
        "4500000003": (True, True, True, False),
        "4500000004": (True, True, False, False),
        "4500000005": (False, False, False, False),
        "4500000006": (True, False, False, False),
    }
    for po, flags in expected.items():
        row = df.loc[po]
        assert (row.is_due, row.on_time, row.in_full, row.otif) == flags, po


def test_supplier_otif(mini_con):
    otif = fetch(mini_con, "kpi_supplier_otif").set_index("supplier_key")
    v1, v2 = otif.loc["100001"], otif.loc["100002"]
    assert (v1.lines_due, v1.lines_on_time, v1.lines_in_full, v1.lines_otif) == (3, 1, 2, 1)
    assert (v2.lines_due, v2.lines_on_time, v2.lines_in_full, v2.lines_otif) == (2, 2, 1, 0)
    assert v1.otif_rate == pytest.approx(1 / 3, abs=1e-4)
    assert v1.avg_days_late_when_late == 2.0


def test_received_quantities_net_of_returns(mini_con):
    df = items(mini_con)
    assert df.loc["4500000004", "received_qty"] == 90
    assert df.loc["4500000004", "received_by_due_qty"] == 100
    assert df.loc["4500000003", "received_by_due_qty"] == 60
    assert df.loc["4500000003", "gr_count"] == 2


def test_lead_time(mini_con):
    lead = fetch(mini_con, "kpi_supplier_lead_time").set_index("supplier_key")
    v1 = lead.loc["100001"]
    assert v1.received_lines == 2  # PO F has no receipt yet
    assert v1.avg_lead_days == 10.5  # 9 and 12 days
    assert v1.planned_lead_days == 10
    assert v1.avg_deviation_days == 0.5


def test_grace_days_parameter(mini_raw):
    con = run_etl(mini_raw, params=EtlParams(grace_days=2))
    df = items(con)
    assert bool(df.loc["4500000002", "on_time"]) is True  # 2 days late, now within grace
    con.close()


def test_inventory_turnover_and_coverage(mini_con):
    t = fetch(mini_con, "kpi_inventory_turnover").set_index("material_key")
    m1 = t.loc["1"]
    assert m1.stock_qty == 100
    assert m1.consumption_qty_12m == 150
    assert m1.consumption_value_12m == 1500
    # month-end stock M1: Dec 50, Jan 150, Feb-May 250, Jun-Oct 150, Nov 100 -> 2050 / 12
    avg_qty = (50 + 150 + 4 * 250 + 5 * 150 + 100) / 12
    assert m1.avg_stock_value == pytest.approx(avg_qty * 10, abs=0.01)
    assert m1.turnover == pytest.approx(1500 / (avg_qty * 10), abs=0.01)
    # last 90 days: 50 consumed -> 0.556/day -> 100 / 0.556 = 180 days
    assert m1.coverage_days == pytest.approx(180.0, abs=0.1)


def test_monthly_inventory_rebuilt_from_movements(mini_con):
    df = mini_con.execute(
        "SELECT year_month, stock_qty FROM fact_inventory_monthly "
        "WHERE material_key = '2' ORDER BY year_month"
    ).df()
    assert dict(zip(df.year_month, df.stock_qty, strict=True))["2026-03"] == 100
    assert df.stock_qty.iloc[-1] == 40  # equals MARD


def test_abc_xyz(mini_con):
    abc = fetch(mini_con, "kpi_abc_xyz").set_index("material_key")
    assert abc.loc["1", "abc_class"] == "A"  # 63.8% of value
    assert abc.loc["2", "abc_class"] == "A"  # cumulative before = 63.8% < 80%
    assert abc.loc["3", "abc_class"] == "C"  # cumulative before = 95.7%
    assert abc.loc["3", "xyz_class"] == "Z"  # demand in 1 of 12 months
    assert abc.loc["3", "months_with_demand"] == 1
    assert abc["value_share"].sum() == pytest.approx(1.0, abs=1e-3)


def test_slow_moving(mini_con):
    slow = fetch(mini_con, "kpi_slow_moving")
    assert slow["material_key"].tolist() == ["3"]
    row = slow.iloc[0]
    assert row.stock_value == 400
    assert row.days_since_last_issue == (date(2026, 11, 30) - date(2026, 1, 10)).days


def test_overview(mini_con):
    ov = overview(mini_con)
    assert ov["po_lines_due"] == 5
    assert ov["otif_rate"] == pytest.approx(0.2)
    assert ov["materials"] == 3
    assert ov["stock_value"] == pytest.approx(100 * 10 + 40 * 5 + 4 * 100)
