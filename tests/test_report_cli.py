import pandas as pd

from sap_mm.cli import main
from sap_mm.quality import run_checks
from sap_mm.report import build_report, md_table

FIGURES = {
    "otif_by_supplier.png",
    "otif_monthly.png",
    "lead_time.png",
    "abc_xyz.png",
    "slow_moving.png",
}


def test_md_table():
    df = pd.DataFrame({"a": [1, 2], "b": [1.5, None], "c": ["x|y", "z"]})
    text = md_table(df)
    assert text.splitlines()[0] == "| a | b | c |"
    assert "| 1 | 1.50 | x\\|y |" in text
    assert "| 2 |  | z |" in text


def test_build_report(generated_con, tmp_path):
    path = build_report(generated_con, run_checks(generated_con), tmp_path)
    text = path.read_text()
    assert "Synthetic data" in text
    assert "## Supplier OTIF" in text and "## Slow-moving stock" in text
    assert {p.name for p in (tmp_path / "figures").iterdir()} == FIGURES
    assert all((tmp_path / "figures" / f).stat().st_size > 5000 for f in FIGURES)


def test_cli_all(tmp_path, capsys):
    rc = main(
        [
            "--raw",
            str(tmp_path / "raw"),
            "--db",
            str(tmp_path / "mm.duckdb"),
            "--out",
            str(tmp_path / "rep"),
            "--materials",
            "30",
            "all",
        ]
    )
    assert rc == 0
    assert (tmp_path / "rep" / "mm_report.md").exists()
    assert (tmp_path / "mm.duckdb").exists()
    out = capsys.readouterr().out
    assert "stock_reconciliation" in out
