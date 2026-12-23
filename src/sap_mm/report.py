"""Markdown report with PNG charts (matplotlib, headless)."""

from __future__ import annotations

from pathlib import Path

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from . import config  # noqa: E402
from .etl import table_counts  # noqa: E402
from .kpis import abc_xyz_matrix, fetch, overview  # noqa: E402

BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
TEXT, MUTED, GRID = "#191919", "#666666", "#e5e5e5"
OTIF_TARGET = 0.95

plt.rcParams.update(
    {
        "font.size": 9,
        "axes.edgecolor": MUTED,
        "axes.labelcolor": TEXT,
        "axes.titleweight": "bold",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "figure.dpi": 110,
    }
)


def md_table(df: pd.DataFrame, floatfmt: str = "{:,.2f}") -> str:
    """Minimal DataFrame -> GitHub Markdown table (avoids the tabulate dependency)."""

    def fmt(v: object) -> str:
        if v is None or (isinstance(v, float) and pd.isna(v)) or v is pd.NaT:
            return ""
        if isinstance(v, float):
            return floatfmt.format(v)
        if isinstance(v, pd.Timestamp):
            return v.strftime("%Y-%m-%d")
        return str(v).replace("|", "\\|")

    header = "| " + " | ".join(str(c) for c in df.columns) + " |"
    sep = "| " + " | ".join("---" for _ in df.columns) + " |"
    rows = ["| " + " | ".join(fmt(v) for v in row) + " |" for row in df.itertuples(index=False)]
    return "\n".join([header, sep, *rows])


def _save(fig: plt.Figure, path: Path) -> Path:
    fig.tight_layout()
    fig.savefig(path, facecolor="white")
    plt.close(fig)
    return path


def chart_otif_by_supplier(df: pd.DataFrame, path: Path) -> Path:
    d = df.sort_values("otif_rate")
    fig, ax = plt.subplots(figsize=(7.5, 0.28 * len(d) + 1.2))
    ax.barh(d["supplier_name"], d["otif_rate"] * 100, color=BLUE, height=0.6)
    ax.axvline(OTIF_TARGET * 100, color=TEXT, lw=1, ls="--")
    ax.text(OTIF_TARGET * 100, len(d) - 0.3, " target 95%", color=TEXT, va="bottom")
    for y, v in enumerate(d["otif_rate"] * 100):
        ax.text(v + 1, y, f"{v:.0f}%", va="center", color=TEXT, fontsize=8)
    ax.set_xlim(0, 108)
    ax.set_xlabel("OTIF (% of due PO lines)")
    ax.set_title("Supplier OTIF, Dec 2025 to Nov 2026")
    ax.grid(axis="x", color=GRID)
    ax.set_axisbelow(True)
    return _save(fig, path)


def chart_otif_monthly(df: pd.DataFrame, path: Path) -> Path:
    fig, ax = plt.subplots(figsize=(7.5, 3.2))
    for col, color, label in (
        ("in_full_rate", AQUA, "In full"),
        ("on_time_rate", ORANGE, "On time"),
        ("otif_rate", BLUE, "OTIF"),
    ):
        ax.plot(df["year_month"], df[col] * 100, color=color, lw=2, marker="o", ms=4, label=label)
        ax.text(len(df) - 0.8, df[col].iloc[-1] * 100, label, color=TEXT, va="center")
    ax.set_ylim(40, 100)
    ax.set_ylabel("% of PO lines due in the month")
    ax.set_title("Delivery performance by due month")
    ax.grid(axis="y", color=GRID)
    ax.tick_params(axis="x", rotation=45)
    ax.set_xlim(-0.5, len(df) + 0.6)
    return _save(fig, path)


def chart_lead_time(df: pd.DataFrame, path: Path) -> Path:
    d = df.sort_values("planned_lead_days")
    fig, ax = plt.subplots(figsize=(7.5, 0.28 * len(d) + 1.2))
    y = range(len(d))
    ax.hlines(y, d["planned_lead_days"], d["p90_lead_days"], color=GRID, lw=2)
    ax.scatter(
        d["planned_lead_days"], y, color=MUTED, s=28, label="Planned (EINDT - BEDAT)", zorder=3
    )
    ax.scatter(d["avg_lead_days"], y, color=BLUE, s=36, label="Actual average", zorder=4)
    ax.scatter(d["p90_lead_days"], y, color=ORANGE, s=36, label="Actual P90", zorder=4)
    ax.set_yticks(list(y), d["supplier_name"])
    ax.set_xlabel("Days from order to first goods receipt")
    ax.set_title("Purchase lead time: planned vs actual")
    ax.grid(axis="x", color=GRID)
    ax.set_axisbelow(True)
    ax.legend(loc="lower right", frameon=False)
    return _save(fig, path)


def chart_abc_xyz(counts: pd.DataFrame, values: pd.DataFrame, path: Path) -> Path:
    share = values / values.to_numpy().sum() * 100
    fig, ax = plt.subplots(figsize=(4.8, 3.8))
    ax.imshow(share.to_numpy(), cmap="Blues", vmin=0, vmax=max(share.to_numpy().max(), 1))
    for i, abc in enumerate(counts.index):
        for j, xyz in enumerate(counts.columns):
            v = share.loc[abc, xyz]
            ax.text(
                j,
                i,
                f"{counts.loc[abc, xyz]} items\n{v:.1f}% value",
                ha="center",
                va="center",
                color="white" if v > share.to_numpy().max() * 0.55 else TEXT,
            )
    ax.set_xticks(range(3), ["X stable", "Y variable", "Z erratic"])
    ax.set_yticks(range(3), ["A", "B", "C"])
    ax.set_title("ABC (value) x XYZ (demand variability)")
    for s in ax.spines.values():
        s.set_visible(False)
    return _save(fig, path)


def chart_slow_moving(df: pd.DataFrame, path: Path) -> Path:
    d = df.head(10).iloc[::-1]
    labels = d["description"] + " (" + d["plant_key"] + ")"
    fig, ax = plt.subplots(figsize=(7.5, 0.32 * len(d) + 1.2))
    ax.barh(labels, d["stock_value"], color=BLUE, height=0.6)
    for y, v in enumerate(d["stock_value"]):
        ax.text(v, y, f" {v:,.0f}", va="center", color=TEXT, fontsize=8)
    ax.set_xlabel("Stock value (BRL)")
    ax.set_title(f"Top slow-moving stock (no consumption > {config.SLOW_MOVING_DAYS} days)")
    ax.grid(axis="x", color=GRID)
    ax.set_axisbelow(True)
    ax.set_xlim(0, d["stock_value"].max() * 1.18 if len(d) else 1)
    return _save(fig, path)


def build_report(
    con: duckdb.DuckDBPyConnection, quality: pd.DataFrame, out_dir: str | Path
) -> Path:
    out = Path(out_dir)
    figs = out / "figures"
    figs.mkdir(parents=True, exist_ok=True)

    ov = overview(con)
    otif = fetch(con, "kpi_supplier_otif")
    otif_m = fetch(con, "kpi_otif_monthly")
    lead = fetch(con, "kpi_supplier_lead_time")
    by_type = fetch(con, "kpi_inventory_turnover_by_type")
    abc = fetch(con, "kpi_abc_xyz")
    slow = fetch(con, "kpi_slow_moving")
    counts, values = abc_xyz_matrix(con, "count"), abc_xyz_matrix(con, "value")

    chart_otif_by_supplier(otif, figs / "otif_by_supplier.png")
    chart_otif_monthly(otif_m, figs / "otif_monthly.png")
    chart_lead_time(lead, figs / "lead_time.png")
    chart_abc_xyz(counts, values, figs / "abc_xyz.png")
    chart_slow_moving(slow, figs / "slow_moving.png")

    n_fail = int((quality["status"] == "FAIL").sum())
    blocking = int(((quality["status"] == "FAIL") & (quality["severity"] == "ERROR")).sum())
    worst = otif.nsmallest(3, "otif_rate")
    on_time = otif["lines_on_time"].sum() / otif["lines_due"].sum()
    in_full = otif["lines_in_full"].sum() / otif["lines_due"].sum()
    type_names = {
        "ROH": "raw material",
        "VERP": "packaging",
        "HIBE": "operating supplies",
        "ERSA": "spare parts",
    }
    top_slow_type = (
        slow.groupby("material_type")["stock_value"].sum().idxmax() if len(slow) else "-"
    )
    fast, slow_t = by_type.iloc[0], by_type.iloc[-1]
    a_share = values.loc["A"].sum() / values.to_numpy().sum()
    counts_tbl = pd.DataFrame([table_counts(con)]).T.reset_index()
    counts_tbl.columns = ["table", "rows"]

    otif_show = otif[
        [
            "supplier_name",
            "country",
            "lines_due",
            "on_time_rate",
            "in_full_rate",
            "otif_rate",
            "avg_days_late_when_late",
        ]
    ].copy()
    for c in ("on_time_rate", "in_full_rate", "otif_rate"):
        otif_show[c] = (otif_show[c] * 100).map("{:.1f}%".format)
    lead_show = lead[
        [
            "supplier_name",
            "received_lines",
            "planned_lead_days",
            "avg_lead_days",
            "p50_lead_days",
            "p90_lead_days",
            "avg_deviation_days",
        ]
    ]
    abc_top = abc.head(10)[
        [
            "material_key",
            "description",
            "material_type",
            "annual_value",
            "cum_share",
            "cv",
            "abc_class",
            "xyz_class",
        ]
    ]
    slow_show = slow.head(10)[
        [
            "material_key",
            "description",
            "plant_key",
            "stock_qty",
            "stock_value",
            "last_issue_date",
            "days_since_last_issue",
        ]
    ]

    lines = [
        "# SAP MM purchasing and inventory report",
        "",
        f"Analysis date **{config.ANALYSIS_DATE:%Y-%m-%d}** (12 months from "
        f"{config.PERIOD_START:%Y-%m-%d}). **Synthetic data**: tables shaped like SAP MM "
        "(MARA, MARC, MARD, MBEW, LFA1, EKKO, EKPO, EKET, MSEG); every value is invented.",
        "Regenerate with `python -m sap_mm all`.",
        "",
        "## Headline KPIs",
        "",
        "| KPI | Value |",
        "| --- | --- |",
        f"| PO lines due in the period | {int(ov['po_lines_due']):,} |",
        f"| Supplier OTIF | {ov['otif_rate']:.1%} (target {OTIF_TARGET:.0%}) |",
        f"| Average purchase lead time | {ov['avg_lead_days']:.1f} days |",
        f"| Purchase order value | BRL {ov['purchase_value']:,.0f} |",
        f"| Stock value (MARD x MBEW price) | BRL {ov['stock_value']:,.0f} |",
        f"| Inventory turnover (12 months) | {ov['turnover']:.1f}x |",
        f"| Slow-moving stock | BRL {ov['slow_moving_value']:,.0f} "
        f"({ov['slow_moving_share']:.1%} of stock value) |",
        f"| A items | {int(ov['a_items'])} of {int(ov['materials'])} materials, "
        f"{a_share:.0%} of consumption value |",
        "",
        "## Key findings",
        "",
        f"- OTIF is **{ov['otif_rate']:.1%}** against a {OTIF_TARGET:.0%} target. "
        f"On-time rate {on_time:.1%} vs in-full rate {in_full:.1%}: "
        + (
            "most misses are about timing, not quantity."
            if in_full > on_time
            else "most misses are about quantity, not timing."
        ),
        "- Lowest OTIF: "
        + ", ".join(
            f"{r.supplier_name} ({r.otif_rate:.0%}, {r.lines_due} lines)"
            for r in worst.itertuples()
        )
        + ".",
        f"- {len(slow)} material/plant combinations hold slow-moving stock worth "
        f"BRL {slow['stock_value'].sum():,.0f}; by value, the largest share is "
        f"{top_slow_type} ({type_names.get(top_slow_type, top_slow_type)}).",
        f"- Turnover is highest for {fast.material_type} ({fast.turnover:.1f}x, "
        f"{fast.days_of_inventory:.0f} days of inventory) and lowest for "
        f"{slow_t.material_type} ({slow_t.turnover:.1f}x, {slow_t.days_of_inventory:.0f} days).",
        "",
        "## Data quality",
        "",
        f"{len(quality)} checks, {n_fail} failed, **{blocking} blocking**. The failures are the "
        "problems injected on purpose by the generator; the ETL drops the duplicate MSEG line "
        "and excludes the orphan material lines.",
        "",
        md_table(quality),
        "",
        "## Supplier OTIF",
        "",
        "![OTIF by supplier](figures/otif_by_supplier.png)",
        "",
        "![OTIF by month](figures/otif_monthly.png)",
        "",
        md_table(otif_show, "{:,.1f}"),
        "",
        "## Purchase lead time",
        "",
        "![Lead time](figures/lead_time.png)",
        "",
        md_table(lead_show, "{:,.1f}"),
        "",
        "## Inventory turnover and coverage",
        "",
        md_table(by_type),
        "",
        "## ABC / XYZ classification",
        "",
        "![ABC XYZ](figures/abc_xyz.png)",
        "",
        "Top 10 materials by consumption value:",
        "",
        md_table(abc_top, "{:,.3f}"),
        "",
        "## Slow-moving stock",
        "",
        "![Slow-moving](figures/slow_moving.png)",
        "",
        md_table(slow_show, "{:,.1f}"),
        "",
        "## Star schema row counts",
        "",
        md_table(counts_tbl),
        "",
    ]
    path = out / "mm_report.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
