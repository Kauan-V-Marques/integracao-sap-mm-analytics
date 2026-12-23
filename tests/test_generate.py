import re

import pandas as pd

from sap_mm.config import RAW_TABLES
from sap_mm.generate import ORPHAN_MATNR, generate, sap_matnr


def test_all_tables_are_text_with_sap_field_names(generated_tables):
    assert set(generated_tables) == set(RAW_TABLES)
    assert {"MATNR", "MTART", "MATKL", "MEINS"} <= set(generated_tables["MARA"].columns)
    assert {"EBELN", "EBELP", "MENGE", "NETPR", "LOEKZ"} <= set(generated_tables["EKPO"].columns)
    assert {"MBLNR", "MJAHR", "ZEILE", "BWART", "SHKZG", "BUDAT_MKPF"} <= set(
        generated_tables["MSEG"].columns
    )
    for df in generated_tables.values():
        assert all(pd.api.types.is_string_dtype(df[c]) for c in df.columns)


def test_sap_formats(generated_tables):
    mara, lfa1, ekpo = (generated_tables[t] for t in ("MARA", "LFA1", "EKPO"))
    assert mara["MATNR"].str.fullmatch(r"\d{18}").all()
    assert lfa1["LIFNR"].str.fullmatch(r"\d{10}").all()
    assert ekpo["EBELN"].str.fullmatch(r"45\d{8}").all()
    assert ekpo["EBELP"].str.fullmatch(r"\d{5}").all()
    assert generated_tables["MSEG"]["BUDAT_MKPF"].str.fullmatch(r"20\d{6}").all()
    assert re.fullmatch(r"\d+\.\d{3}", ekpo["MENGE"].iloc[0])


def test_deterministic():
    a, b = generate(seed=7, n_materials=15), generate(seed=7, n_materials=15)
    for name in a:
        pd.testing.assert_frame_equal(a[name], b[name])


def test_movement_types_and_volumes(generated_tables):
    mseg = generated_tables["MSEG"]
    assert set(mseg["BWART"]) == {"101", "122", "201", "261", "561"}
    assert len(generated_tables["MARA"]) == 120
    assert len(generated_tables["EKPO"]) > 500
    assert len(mseg) > 5000


def test_injected_issues_present(generated_tables):
    mseg = generated_tables["MSEG"]
    assert mseg.duplicated(["MBLNR", "MJAHR", "ZEILE"]).sum() == 1
    assert (mseg["MATNR"] == sap_matnr(ORPHAN_MATNR)).sum() == 2
    assert (generated_tables["EKPO"]["LOEKZ"] == "L").sum() == 1
    assert (generated_tables["LFA1"]["LAND1"] == "").sum() == 1
