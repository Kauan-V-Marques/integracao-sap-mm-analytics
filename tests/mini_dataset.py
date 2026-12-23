"""A tiny hand-written SAP extract with known answers, used to test the KPI logic.

Purchase orders (plant 1000, analysis date 2026-11-30):

====  ======  ====  =====  ==========  ==========  ===============================  =========
PO    vendor  mat.  qty    ordered     due         goods receipts                   expected
====  ======  ====  =====  ==========  ==========  ===============================  =========
A/10  V1      M1    100    2026-01-05  2026-01-15  100 on 01-14                     OT IF OTIF
A/20  V1      M1    100    (deleted, LOEKZ = L)                                     excluded
B/10  V1      M1    100    2026-02-01  2026-02-11  100 on 02-13                     IF
C/10  V2      M2    100    2026-03-01  2026-03-11  60 on 03-10, 40 on 03-20         OT IF
D/10  V2      M2    100    2026-04-01  2026-04-11  100 on 04-11, return 10 on 04-15 OT
E/10  V2      M2    50     2026-11-25  2026-12-10  -                                not due
F/10  V1      M1    100    2026-11-01  2026-11-20  -                                miss
====  ======  ====  =====  ==========  ==========  ===============================  =========

Consumption: M1 100 (06-15) + 50 (11-20) at 10.00; M2 150 (10-01) at 5.00;
M3 (spare part) 1 unit on 2026-01-10 at 100.00 -> slow-moving.
"""

from __future__ import annotations

import csv
from pathlib import Path

from sap_mm.generate import sap_lifnr, sap_matnr

V1, V2 = sap_lifnr(100001), sap_lifnr(100002)
M1, M2, M3 = sap_matnr(1), sap_matnr(2), sap_matnr(3)
PRICE = {M1: 10.0, M2: 5.0, M3: 100.0}
STOCK = {M1: 100.0, M2: 40.0, M3: 4.0}  # = sum of the movements below


def _po(ebeln, ebelp, lifnr, matnr, qty, bedat, eindt, wemng, loekz=""):
    return ebeln, ebelp, lifnr, matnr, qty, bedat, eindt, wemng, loekz


POS = [
    _po("4500000001", "00010", V1, M1, 100, "20260105", "20260115", 100),
    _po("4500000001", "00020", V1, M1, 100, "20260105", "20260115", 0, "L"),
    _po("4500000002", "00010", V1, M1, 100, "20260201", "20260211", 100),
    _po("4500000003", "00010", V2, M2, 100, "20260301", "20260311", 100),
    _po("4500000004", "00010", V2, M2, 100, "20260401", "20260411", 90),
    _po("4500000005", "00010", V2, M2, 50, "20261125", "20261210", 0),
    _po("4500000006", "00010", V1, M1, 100, "20261101", "20261120", 0),
]

# (bwart, matnr, qty, date, ebeln, ebelp)
MOVES = [
    ("561", M1, 50, "20251201", "", ""),
    ("561", M3, 5, "20251201", "", ""),
    ("101", M1, 100, "20260114", "4500000001", "00010"),
    ("101", M1, 100, "20260213", "4500000002", "00010"),
    ("101", M2, 60, "20260310", "4500000003", "00010"),
    ("101", M2, 40, "20260320", "4500000003", "00010"),
    ("101", M2, 100, "20260411", "4500000004", "00010"),
    ("122", M2, 10, "20260415", "4500000004", "00010"),
    ("261", M1, 100, "20260615", "", ""),
    ("261", M1, 50, "20261120", "", ""),
    ("261", M2, 150, "20261001", "", ""),
    ("201", M3, 1, "20260110", "", ""),
]


def _write(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def write_mini_dataset(out: Path, stock_override: dict[str, float] | None = None) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    stock = {**STOCK, **(stock_override or {})}
    mats = [
        (M1, "ROH", "KG", "Steel sheet T1"),
        (M2, "ROH", "KG", "PP resin T2"),
        (M3, "ERSA", "PC", "Bearing T3"),
    ]
    _write(
        out / "T001W.csv",
        [{"WERKS": "1000", "NAME1": "Plant A", "ORT01": "City", "LAND1": "BR", "BWKEY": "1000"}],
    )
    _write(
        out / "MARA.csv",
        [
            {
                "MATNR": m,
                "ERSDA": "20200101",
                "MTART": t,
                "MATKL": "G",
                "MEINS": u,
                "BRGEW": "1.000",
                "NTGEW": "1.000",
                "GEWEI": "KG",
                "LVORM": "",
            }
            for m, t, u, _ in mats
        ],
    )
    _write(out / "MAKT.csv", [{"MATNR": m, "SPRAS": "E", "MAKTX": d} for m, _, _, d in mats])
    _write(
        out / "MARC.csv",
        [
            {
                "MATNR": m,
                "WERKS": "1000",
                "DISMM": "VB",
                "DISPO": "001",
                "BESKZ": "F",
                "PLIFZ": "10",
                "MINBE": "10.000",
                "EISBE": "5.000",
                "BSTMI": "10.000",
                "LVORM": "",
            }
            for m, *_ in mats
        ],
    )
    lgort = {M1: "0001", M2: "0001", M3: "0002"}
    _write(
        out / "MARD.csv",
        [
            {
                "MATNR": m,
                "WERKS": "1000",
                "LGORT": lgort[m],
                "LABST": f"{stock[m]:.3f}",
                "INSME": "0.000",
                "SPEME": "0.000",
            }
            for m, *_ in mats
        ],
    )
    _write(
        out / "MBEW.csv",
        [
            {
                "MATNR": m,
                "BWKEY": "1000",
                "VPRSV": "V",
                "VERPR": f"{PRICE[m]:.2f}",
                "STPRS": f"{PRICE[m]:.2f}",
                "PEINH": "1",
                "LBKUM": f"{stock[m]:.3f}",
                "SALK3": f"{stock[m] * PRICE[m]:.2f}",
            }
            for m, *_ in mats
        ],
    )
    _write(
        out / "LFA1.csv",
        [
            {
                "LIFNR": v,
                "NAME1": n,
                "LAND1": "BR",
                "ORT01": "City",
                "KTOKK": "LIEF",
                "ERDAT": "20200101",
                "SPERR": "",
            }
            for v, n in ((V1, "Vendor One"), (V2, "Vendor Two"))
        ],
    )
    headers = {}
    for ebeln, _, lifnr, _, _, bedat, *_ in POS:
        headers[ebeln] = {
            "EBELN": ebeln,
            "BUKRS": "1000",
            "BSTYP": "F",
            "BSART": "NB",
            "LIFNR": lifnr,
            "EKORG": "1000",
            "EKGRP": "001",
            "BEDAT": bedat,
            "WAERS": "BRL",
        }
    _write(out / "EKKO.csv", list(headers.values()))
    _write(
        out / "EKPO.csv",
        [
            {
                "EBELN": e,
                "EBELP": p,
                "MATNR": m,
                "WERKS": "1000",
                "LGORT": lgort[m],
                "MATKL": "G",
                "MENGE": f"{q:.3f}",
                "MEINS": "KG",
                "NETPR": f"{PRICE[m]:.2f}",
                "PEINH": "1",
                "NETWR": f"{q * PRICE[m]:.2f}",
                "LOEKZ": lo,
                "ELIKZ": "",
            }
            for e, p, _, m, q, _, _, _, lo in POS
        ],
    )
    _write(
        out / "EKET.csv",
        [
            {
                "EBELN": e,
                "EBELP": p,
                "ETENR": "0001",
                "EINDT": d,
                "MENGE": f"{q:.3f}",
                "WEMNG": f"{w:.3f}",
            }
            for e, p, _, _, q, _, d, w, _ in POS
        ],
    )
    vendor_of = {e: v for e, _, v, *_ in POS}
    rows = []
    for i, (bwart, m, q, d, ebeln, ebelp) in enumerate(MOVES, start=1):
        rows.append(
            {
                "MBLNR": str(4900000000 + i),
                "MJAHR": d[:4],
                "ZEILE": "0001",
                "BWART": bwart,
                "MATNR": m,
                "WERKS": "1000",
                "LGORT": lgort[m],
                "LIFNR": vendor_of.get(ebeln, ""),
                "EBELN": ebeln,
                "EBELP": ebelp,
                "MENGE": f"{q:.3f}",
                "MEINS": "KG",
                "DMBTR": f"{q * PRICE[m]:.2f}",
                "WAERS": "BRL",
                "SHKZG": "S" if bwart in ("101", "561") else "H",
                "BUDAT_MKPF": d,
            }
        )
    _write(out / "MSEG.csv", rows)
    return out
