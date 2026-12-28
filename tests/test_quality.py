import csv

from tests_helpers import write_mini_with

from sap_mm.etl import run_etl
from sap_mm.quality import blocking_failures, run_checks


def results(con):
    return run_checks(con).set_index("check")


def test_clean_mini_dataset_passes_everything(mini_con):
    r = results(mini_con)
    failing = r[r.status == "FAIL"]
    assert failing.empty, failing
    assert r.loc["deleted_po_items", "rows"] == 1
    assert r.loc["deleted_po_items", "status"] == "INFO"


def test_generated_data_flags_exactly_the_injected_issues(generated_con):
    r = results(generated_con)
    failing = r[r.status == "FAIL"]["rows"].to_dict()
    assert failing == {"pk_mseg": 1, "fk_mseg_mara": 2, "lfa1_country": 1}
    assert r.loc["deleted_po_items", "rows"] == 1
    assert blocking_failures(run_checks(generated_con)).empty


def test_stock_mismatch_is_blocking(tmp_path):
    raw = write_mini_with(tmp_path, stock_override={"000000000000000001": 999.0})
    con = run_etl(raw)
    blocking = blocking_failures(run_checks(con))
    # MARD and MBEW were both changed, so only the movement reconciliation breaks
    assert blocking["check"].tolist() == ["stock_reconciliation"]
    con.close()


def test_movements_in_a_location_missing_from_mard_are_blocking(tmp_path):
    raw = write_mini_with(tmp_path)
    with (raw / "MSEG.csv").open(newline="") as fh:
        rows = list(csv.DictReader(fh))
    # opening balance posted to storage location 0009, which has no MARD row
    rows.append({**rows[0], "MBLNR": "4900000099", "LGORT": "0009"})
    with (raw / "MSEG.csv").open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    con = run_etl(raw)
    r = results(con)
    assert r.loc["stock_reconciliation", "rows"] == 1
    assert r.loc["stock_reconciliation", "status"] == "FAIL"
    con.close()


def test_bad_movement_type_and_sign(tmp_path):
    raw = write_mini_with(tmp_path)
    mseg = (raw / "MSEG.csv").read_text().splitlines()
    mseg[-1] = mseg[-1].replace(",201,", ",999,")  # unknown movement type
    (raw / "MSEG.csv").write_text("\n".join(mseg) + "\n")
    con = run_etl(raw)
    r = results(con)
    assert r.loc["domain_bwart", "rows"] == 1
    assert r.loc["domain_bwart", "status"] == "FAIL"
    con.close()
