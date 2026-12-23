"""Synthetic data shaped like SAP ECC / S/4HANA Materials Management tables.

Field names follow the public SAP table definitions (MARA, MARC, MARD, MBEW,
MAKT, T001W, LFA1, EKKO, EKPO, EKET, MSEG). Values are invented: no real
company, supplier or material is represented.

The tables are produced by a small day-by-day simulation, so they are
internally consistent the way an SAP extract is:

* an opening balance is posted with movement type 561 on the first day;
* consumption is posted with 261 (production) or 201 (cost center);
* a reorder-point rule creates purchase orders (EKKO/EKPO/EKET) and the
  supplier's reliability decides when, and how much, is received (101);
  a few receipts are partly returned to the vendor (122);
* MARD and MBEW hold the stock that results from all movements.

Values are written the way an SE16N/ABAP export looks: everything is text,
material and vendor numbers keep their leading zeros, dates are YYYYMMDD and
quantities have three decimals. The ETL is responsible for typing them.

A few data-quality problems are injected on purpose (see :data:`INJECTED_ISSUES`).
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from .config import ANALYSIS_DATE, PERIOD_START, RAW_TABLES

PLANTS = (
    # WERKS, NAME1, ORT01, LAND1
    ("1000", "Plant Campinas", "Campinas", "BR"),
    ("2000", "Plant Joinville", "Joinville", "BR"),
)

# MATKL, MTART, MEINS, description stems, price range (BRL per unit), monthly qty range
MATERIAL_GROUPS = (
    ("RM-STEEL", "ROH", "KG", ("Steel sheet", "Steel bar", "Steel coil"), (6, 15), (800, 6000)),
    ("RM-ALUM", "ROH", "KG", ("Aluminium profile", "Aluminium ingot"), (12, 30), (300, 3000)),
    ("RM-POLY", "ROH", "KG", ("PP resin", "ABS pellets", "Nylon granules"), (8, 25), (400, 4000)),
    (
        "PK-PACK",
        "VERP",
        "PC",
        ("Carton box", "Wood pallet", "Stretch film roll"),
        (2, 60),
        (200, 3000),
    ),
    ("MRO-ELEC", "HIBE", "PC", ("Contactor", "Proximity sensor", "Fuse"), (20, 400), (5, 80)),
    ("SP-MECH", "ERSA", "PC", ("Bearing", "Gear", "Seal kit"), (30, 900), (2, 25)),
)

SUPPLIER_NAMES = (
    "Alfa Metais Ltda",
    "Beta Polimeros S.A.",
    "Gama Embalagens Ltda",
    "Delta Componentes Ltda",
    "Epsilon Aco S.A.",
    "Zeta Industrial Ltda",
    "Eta Plasticos Ltda",
    "Teta Eletrica S.A.",
    "Iota Rolamentos Ltda",
    "Kappa Logistica Ltda",
    "Lambda Aluminio S.A.",
    "Mu Suprimentos Ltda",
    "Nu Automacao Ltda",
    "Xi Resinas S.A.",
    "Omicron Pecas Ltda",
    "Pi Papelao Ltda",
    "Rho Tech GmbH",
    "Sigma Parts Co.",
    "Tau Bearings GmbH",
    "Upsilon Supply Inc.",
)
SUPPLIER_COUNTRY = {16: "DE", 17: "CN", 18: "DE", 19: "US"}  # index -> LAND1, rest are BR
CITIES_BR = ("Sao Paulo", "Curitiba", "Belo Horizonte", "Porto Alegre", "Campinas", "Joinville")
CITIES_INT = {"DE": "Stuttgart", "CN": "Ningbo", "US": "Houston"}

INJECTED_ISSUES = {
    "duplicate_mseg_line": "one MSEG line exported twice (same MBLNR/MJAHR/ZEILE)",
    "orphan_material_in_mseg": "two MSEG lines for material 999999, which is not in MARA",
    "deleted_po_item": "one EKPO item flagged LOEKZ = 'L' (must be ignored by KPIs)",
    "supplier_without_country": "one LFA1 vendor with blank LAND1",
}
ORPHAN_MATNR = "999999"


@dataclass
class Supplier:
    lifnr: str
    name: str
    country: str
    groups: tuple[str, ...]
    on_time_p: float
    max_delay: int
    fill_rate: float


@dataclass
class Material:
    matnr: str
    group: str
    mtart: str
    meins: str
    description: str
    price: float
    monthly_qty: float
    pattern: str  # X / Y / Z demand behaviour used by the simulation
    dead_after: date | None
    plants: tuple[str, ...]
    supplier: Supplier
    lead_days: int


@dataclass
class _Tables:
    rows: dict[str, list[dict]] = field(default_factory=lambda: defaultdict(list))
    next_mblnr: int = 4900000001
    next_ebeln: int = 4500000001


def sap_matnr(n: int | str) -> str:
    return str(n).zfill(18)


def sap_lifnr(n: int | str) -> str:
    return str(n).zfill(10)


def sap_date(d: date) -> str:
    return d.strftime("%Y%m%d")


def sap_qty(q: float) -> str:
    return f"{q:.3f}"


def sap_amount(a: float) -> str:
    return f"{a:.2f}"


def _month_starts() -> list[date]:
    months, d = [], PERIOD_START
    while d <= ANALYSIS_DATE:
        months.append(d)
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return months


def _business_days(start: date, end: date) -> list[date]:
    days, d = [], start
    while d <= end:
        if d.weekday() < 5:
            days.append(d)
        d += timedelta(days=1)
    return days


def _make_suppliers(rng: np.random.Generator) -> list[Supplier]:
    groups = [g[0] for g in MATERIAL_GROUPS]
    suppliers = []
    for i, name in enumerate(SUPPLIER_NAMES):
        country = SUPPLIER_COUNTRY.get(i, "BR")
        served = tuple(rng.choice(groups, size=int(rng.integers(1, 3)), replace=False))
        # Reliability profile: a few excellent, most good, some poor.
        tier = rng.choice(["excellent", "good", "poor"], p=[0.25, 0.5, 0.25])
        on_time = {"excellent": 0.95, "good": 0.82, "poor": 0.6}[tier] + rng.uniform(-0.04, 0.04)
        fill = {"excellent": 0.97, "good": 0.9, "poor": 0.75}[tier] + rng.uniform(-0.03, 0.03)
        suppliers.append(
            Supplier(
                lifnr=sap_lifnr(100001 + i),
                name=name,
                country=country,
                groups=served,
                on_time_p=float(min(on_time, 0.99)),
                max_delay=int(rng.integers(6, 20)) if tier != "excellent" else 5,
                fill_rate=float(min(fill, 0.995)),
            )
        )
    # Make sure every material group has at least one supplier.
    for g in groups:
        if not any(g in s.groups for s in suppliers):
            suppliers[int(rng.integers(len(suppliers)))].groups += (g,)
    return suppliers


def _make_materials(rng: np.random.Generator, suppliers: list[Supplier], n: int) -> list[Material]:
    materials = []
    weights = np.array([0.18, 0.12, 0.15, 0.15, 0.2, 0.2])
    for i in range(n):
        gi = int(rng.choice(len(MATERIAL_GROUPS), p=weights / weights.sum()))
        matkl, mtart, meins, stems, (p_lo, p_hi), (q_lo, q_hi) = MATERIAL_GROUPS[gi]
        stem = stems[int(rng.integers(len(stems)))]
        candidates = [s for s in suppliers if matkl in s.groups]
        supplier = candidates[int(rng.integers(len(candidates)))]
        base_lead = {"BR": (5, 21), "DE": (35, 55), "CN": (45, 70), "US": (30, 45)}[
            supplier.country
        ]
        dead_p = 0.18 if mtart in ("ERSA", "HIBE") else 0.05
        dead_after = None
        if rng.random() < dead_p:
            dead_after = PERIOD_START + timedelta(days=int(rng.integers(20, 150)))
        pattern = str(rng.choice(["X", "Y", "Z"], p=[0.45, 0.3, 0.25]))
        if mtart == "ERSA":
            pattern = "Z" if rng.random() < 0.7 else pattern
        materials.append(
            Material(
                matnr=str(100001 + i),
                group=matkl,
                mtart=mtart,
                meins=meins,
                description=f"{stem} {chr(65 + int(rng.integers(26)))}{int(rng.integers(10, 99))}",
                price=round(float(math.exp(rng.uniform(math.log(p_lo), math.log(p_hi)))), 2),
                monthly_qty=float(math.exp(rng.uniform(math.log(q_lo), math.log(q_hi)))),
                pattern=pattern,
                dead_after=dead_after,
                plants=("1000", "2000")
                if rng.random() < 0.3
                else (str(rng.choice(["1000", "2000"])),),
                supplier=supplier,
                lead_days=int(rng.integers(*base_lead)),
            )
        )
    return materials


def _monthly_demand(rng: np.random.Generator, mat: Material, month_idx: int) -> float:
    if mat.pattern == "X":
        factor = 1 + rng.normal(0, 0.12)
    elif mat.pattern == "Y":
        factor = 1 + 0.45 * math.sin(2 * math.pi * month_idx / 12) + rng.normal(0, 0.2)
    else:  # lumpy: many empty months, occasional big ones
        factor = 0.0 if rng.random() < 0.5 else rng.gamma(1.2, 1.6)
    return max(factor, 0.0) * mat.monthly_qty


def _issue_events(rng: np.random.Generator, mat: Material, month: date) -> list[tuple[date, float]]:
    nxt = date(month.year + (month.month == 12), month.month % 12 + 1, 1)
    days = [d for d in _business_days(month, nxt - timedelta(days=1)) if d <= ANALYSIS_DATE]
    if mat.dead_after is not None:
        days = [d for d in days if d < mat.dead_after]
    if not days:
        return []
    total = _monthly_demand(rng, mat, month.month)
    n_events = {"X": 8, "Y": 6, "Z": int(rng.integers(1, 3))}[mat.pattern]
    picked = sorted(rng.choice(days, size=min(n_events, len(days)), replace=False))
    per_event = total / len(picked)
    out = []
    for d in picked:
        qty = round(per_event * rng.uniform(0.7, 1.3))
        if qty > 0:
            out.append((d, float(qty)))
    return out


def _simulate_material_plant(
    rng: np.random.Generator, mat: Material, werks: str, t: _Tables, months: list[date]
) -> dict:
    """Simulate one material in one plant; appends MSEG / PO rows to ``t``."""
    monthly = mat.monthly_qty
    safety = round(0.4 * monthly)
    reorder_point = round(safety + monthly * mat.lead_days / 30)
    lot = max(10, round(monthly * 1.5, -1))
    lgort = "0001" if mat.mtart in ("ROH", "VERP") else "0002"
    issue_bwart = "261" if mat.mtart in ("ROH", "VERP") else "201"

    issues: dict[date, float] = defaultdict(float)
    for m in months:
        for d, q in _issue_events(rng, mat, m):
            issues[d] += q

    opening = float(reorder_point + round(monthly * rng.uniform(0.3, 1.0)))
    if mat.dead_after is not None:
        opening += round(monthly * rng.uniform(2, 5))  # leftover stock becomes slow-moving
    on_hand = opening
    receipts: dict[date, list[tuple[float, int, str]]] = defaultdict(list)
    open_qty = 0.0
    pos: list[dict] = []

    def post(d: date, bwart: str, qty: float, item_idx: int | None = None) -> None:
        shkzg = "S" if bwart in ("101", "561") else "H"
        t.rows["MSEG"].append(
            {
                "MBLNR": str(t.next_mblnr),
                "MJAHR": str(d.year),
                "ZEILE": "0001",
                "BWART": bwart,
                "MATNR": sap_matnr(mat.matnr),
                "WERKS": werks,
                "LGORT": lgort,
                "LIFNR": mat.supplier.lifnr if bwart in ("101", "122") else "",
                "EBELN": "",  # filled in once PO numbers are assigned
                "EBELP": "",
                "MENGE": sap_qty(qty),
                "MEINS": mat.meins,
                "DMBTR": sap_amount(qty * mat.price),
                "WAERS": "BRL",
                "SHKZG": shkzg,
                "BUDAT_MKPF": sap_date(d),
                "_item": item_idx,
            }
        )
        t.next_mblnr += 1

    post(PERIOD_START, "561", opening)
    day = PERIOD_START
    while day <= ANALYSIS_DATE:
        for qty, item_idx, kind in receipts.pop(day, []):
            po = pos[item_idx]
            if kind == "101":
                on_hand += qty
                open_qty -= qty
                po["received"] += qty
            else:  # 122 return to vendor
                on_hand -= qty
                po["received"] -= qty
            post(day, kind, qty, item_idx)
        want = issues.get(day, 0.0)
        if want > 0:
            qty = min(want, on_hand)  # cannot issue more than is on hand
            if qty > 0:
                on_hand -= qty
                post(day, issue_bwart, qty)
        still_active = mat.dead_after is None or day < mat.dead_after
        if day.weekday() < 5 and still_active and on_hand + open_qty <= reorder_point:
            qty = float(max(lot, reorder_point * 1.2 - on_hand - open_qty))
            qty = float(math.ceil(qty / 10) * 10)
            due = day + timedelta(days=mat.lead_days)
            item_idx = len(pos)
            pos.append({"bedat": day, "eindt": due, "menge": qty, "received": 0.0, "elikz": ""})
            open_qty += qty
            s = mat.supplier
            delay = (
                int(rng.integers(-3, 1))
                if rng.random() < s.on_time_p
                else int(rng.integers(1, s.max_delay + 1))
            )
            first_date = due + timedelta(days=delay)
            if rng.random() < s.fill_rate:
                receipts[first_date].append((qty, item_idx, "101"))
                if rng.random() < 0.03:  # small quality return a few days later
                    ret = float(max(1, round(qty * rng.uniform(0.03, 0.1))))
                    receipts[first_date + timedelta(days=4)].append((ret, item_idx, "122"))
            else:
                part = float(round(qty * rng.uniform(0.6, 0.95)))
                receipts[first_date].append((part, item_idx, "101"))
                if rng.random() < 0.7:
                    later = first_date + timedelta(days=int(rng.integers(5, 16)))
                    receipts[later].append((qty - part, item_idx, "101"))
                else:
                    pos[item_idx]["elikz"] = "X"  # supplier short-closed the line
                    open_qty -= qty - part
        day += timedelta(days=1)

    return {
        "matnr": mat.matnr,
        "werks": werks,
        "lgort": lgort,
        "on_hand": on_hand,
        "pos": pos,
        "safety": safety,
        "reorder_point": reorder_point,
        "lot": lot,
    }


def generate(seed: int = 2026, n_materials: int = 120) -> dict[str, pd.DataFrame]:
    """Return ``{"MARA": DataFrame, ...}`` with every column as text (SAP export style)."""
    rng = np.random.default_rng(seed)
    suppliers = _make_suppliers(rng)
    materials = _make_materials(rng, suppliers, n_materials)
    months = _month_starts()
    t = _Tables()

    for werks, name, city, land in PLANTS:
        t.rows["T001W"].append(
            {"WERKS": werks, "NAME1": name, "ORT01": city, "LAND1": land, "BWKEY": werks}
        )
    for i, s in enumerate(suppliers):
        t.rows["LFA1"].append(
            {
                "LIFNR": s.lifnr,
                "NAME1": s.name,
                "LAND1": s.country,
                "ORT01": CITIES_INT.get(s.country, CITIES_BR[i % len(CITIES_BR)]),
                "KTOKK": "LIEF" if s.country == "BR" else "LIFA",
                "ERDAT": sap_date(date(2018 + i % 6, 1 + i % 12, 1 + i % 27)),
                "SPERR": "",
            }
        )

    po_items: list[tuple[Material, dict, dict]] = []  # (material, sim result, po dict)
    mseg_start = 0
    for mat in materials:
        t.rows["MARA"].append(
            {
                "MATNR": sap_matnr(mat.matnr),
                "ERSDA": sap_date(date(2019 + int(mat.matnr) % 6, 1 + int(mat.matnr) % 12, 15)),
                "MTART": mat.mtart,
                "MATKL": mat.group,
                "MEINS": mat.meins,
                "BRGEW": sap_qty(1.0 if mat.meins == "KG" else float(rng.uniform(0.1, 25))),
                "NTGEW": sap_qty(1.0 if mat.meins == "KG" else float(rng.uniform(0.1, 24))),
                "GEWEI": "KG",
                "LVORM": "",
            }
        )
        t.rows["MAKT"].append(
            {"MATNR": sap_matnr(mat.matnr), "SPRAS": "E", "MAKTX": mat.description}
        )
        for werks in mat.plants:
            res = _simulate_material_plant(rng, mat, werks, t, months)
            # Resolve the PO item index stored in EBELP of MSEG rows into real EBELN/EBELP later.
            for po in res["pos"]:
                po_items.append((mat, res, po))
                po["mseg_rows"] = []
            for row in t.rows["MSEG"][mseg_start:]:
                if row["BWART"] in ("101", "122"):
                    res["pos"][row["_item"]]["mseg_rows"].append(row)
            mseg_start = len(t.rows["MSEG"])
            t.rows["MARC"].append(
                {
                    "MATNR": sap_matnr(mat.matnr),
                    "WERKS": werks,
                    "DISMM": "VB" if mat.pattern != "Z" else "PD",
                    "DISPO": {"ROH": "001", "VERP": "002"}.get(mat.mtart, "003"),
                    "BESKZ": "F",
                    "PLIFZ": str(mat.lead_days),
                    "MINBE": sap_qty(res["reorder_point"]),
                    "EISBE": sap_qty(res["safety"]),
                    "BSTMI": sap_qty(res["lot"]),
                    "LVORM": "",
                }
            )
            quality = float(round(res["on_hand"] * 0.02)) if rng.random() < 0.1 else 0.0
            t.rows["MARD"].append(
                {
                    "MATNR": sap_matnr(mat.matnr),
                    "WERKS": werks,
                    "LGORT": res["lgort"],
                    "LABST": sap_qty(res["on_hand"] - quality),
                    "INSME": sap_qty(quality),
                    "SPEME": sap_qty(0),
                }
            )
            t.rows["MBEW"].append(
                {
                    "MATNR": sap_matnr(mat.matnr),
                    "BWKEY": werks,
                    "VPRSV": "V" if mat.mtart in ("ROH", "VERP") else "S",
                    "VERPR": sap_amount(mat.price),
                    "STPRS": sap_amount(mat.price),
                    "PEINH": "1",
                    "LBKUM": sap_qty(res["on_hand"]),
                    "SALK3": sap_amount(res["on_hand"] * mat.price),
                }
            )

    # Group PO items into headers: same supplier, plant and order date -> one EKKO.
    headers: dict[tuple[str, str, date], str] = {}
    item_counter: dict[str, int] = defaultdict(int)
    for mat, res, po in sorted(po_items, key=lambda x: (x[2]["bedat"], x[0].supplier.lifnr)):
        key = (mat.supplier.lifnr, res["werks"], po["bedat"])
        if key not in headers:
            ebeln = str(t.next_ebeln)
            t.next_ebeln += 1
            headers[key] = ebeln
            t.rows["EKKO"].append(
                {
                    "EBELN": ebeln,
                    "BUKRS": "1000",
                    "BSTYP": "F",
                    "BSART": "NB",
                    "LIFNR": mat.supplier.lifnr,
                    "EKORG": "1000",
                    "EKGRP": {"ROH": "001", "VERP": "002"}.get(mat.mtart, "003"),
                    "BEDAT": sap_date(po["bedat"]),
                    "WAERS": "BRL",
                }
            )
        ebeln = headers[key]
        item_counter[ebeln] += 10
        ebelp = str(item_counter[ebeln]).zfill(5)
        delivered = sum(
            float(r["MENGE"]) * (1 if r["BWART"] == "101" else -1) for r in po["mseg_rows"]
        )
        t.rows["EKPO"].append(
            {
                "EBELN": ebeln,
                "EBELP": ebelp,
                "MATNR": sap_matnr(mat.matnr),
                "WERKS": res["werks"],
                "LGORT": res["lgort"],
                "MATKL": mat.group,
                "MENGE": sap_qty(po["menge"]),
                "MEINS": mat.meins,
                "NETPR": sap_amount(mat.price),
                "PEINH": "1",
                "NETWR": sap_amount(po["menge"] * mat.price),
                "LOEKZ": "",
                "ELIKZ": po["elikz"] or ("X" if delivered >= po["menge"] else ""),
            }
        )
        t.rows["EKET"].append(
            {
                "EBELN": ebeln,
                "EBELP": ebelp,
                "ETENR": "0001",
                "EINDT": sap_date(po["eindt"]),
                "MENGE": sap_qty(po["menge"]),
                "WEMNG": sap_qty(max(delivered, 0.0)),
            }
        )
        for r in po["mseg_rows"]:
            r["EBELN"], r["EBELP"] = ebeln, ebelp

    for row in t.rows["MSEG"]:
        del row["_item"]
    _inject_issues(t, rng)
    return {name: pd.DataFrame(t.rows[name]).astype(str) for name in RAW_TABLES}


def _inject_issues(t: _Tables, rng: np.random.Generator) -> None:
    mseg = t.rows["MSEG"]
    issues_261 = [r for r in mseg if r["BWART"] == "261"]
    mseg.append(dict(issues_261[int(rng.integers(len(issues_261)))]))  # duplicate_mseg_line
    for k in range(2):  # orphan_material_in_mseg
        mseg.append(
            {
                **mseg[0],
                "MBLNR": str(t.next_mblnr + k),
                "BWART": "201",
                "SHKZG": "H",
                "MATNR": sap_matnr(ORPHAN_MATNR),
                "MENGE": sap_qty(5),
                "DMBTR": sap_amount(50),
                "BUDAT_MKPF": sap_date(date(2026, 6, 10 + k)),
                "LIFNR": "",
                "EBELN": "",
                "EBELP": "",
            }
        )
    # deleted_po_item: an extra item on an existing PO, deleted before any delivery.
    first = t.rows["EKPO"][0]
    t.rows["EKPO"].append(
        {
            **first,
            "EBELP": "00990",
            "LOEKZ": "L",
            "ELIKZ": "",
            "MENGE": sap_qty(100),
            "NETWR": sap_amount(100 * float(first["NETPR"])),
        }
    )
    ekkos = {r["EBELN"]: r for r in t.rows["EKKO"]}
    bedat = ekkos[first["EBELN"]]["BEDAT"]
    t.rows["EKET"].append(
        {
            "EBELN": first["EBELN"],
            "EBELP": "00990",
            "ETENR": "0001",
            "EINDT": bedat,
            "MENGE": sap_qty(100),
            "WEMNG": sap_qty(0),
        }
    )
    t.rows["LFA1"][5]["LAND1"] = ""  # supplier_without_country


def write_csv(tables: dict[str, pd.DataFrame], out_dir: str | Path) -> list[Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, df in tables.items():
        path = out / f"{name}.csv"
        df.to_csv(path, index=False)
        paths.append(path)
    return paths
