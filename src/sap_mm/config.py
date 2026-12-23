"""Shared constants: analysis window, KPI thresholds and SAP code lists."""

from __future__ import annotations

from datetime import date

# Twelve full months of history, ending on the analysis ("as of") date.
PERIOD_START = date(2025, 12, 1)
ANALYSIS_DATE = date(2026, 11, 30)

# OTIF: a line is "in full" when at least this share of the ordered quantity arrived.
IN_FULL_TOLERANCE = 0.98
# Days of grace after the scheduled delivery date (EKET-EINDT) still counted as on time.
ON_TIME_GRACE_DAYS = 0
# ABC by cumulative share of annual consumption value.
ABC_A_LIMIT = 0.80
ABC_B_LIMIT = 0.95
# XYZ by coefficient of variation of monthly consumption quantity.
XYZ_X_LIMIT = 0.5
XYZ_Y_LIMIT = 1.0
# Stock with no consumption for this many days is "slow-moving".
SLOW_MOVING_DAYS = 180

# Movement types (MSEG-BWART) used in this dataset.
#   101 goods receipt for purchase order     122 return delivery to vendor
#   201 goods issue to cost center           261 goods issue to production order
#   561 initial entry of stock balances
MOVEMENT_TYPES = {
    "101": ("receipt", "S"),
    "122": ("return_to_vendor", "H"),
    "201": ("issue", "H"),
    "261": ("issue", "H"),
    "561": ("initial_stock", "S"),
}

RAW_TABLES = (
    "T001W",
    "MARA",
    "MAKT",
    "MARC",
    "MARD",
    "MBEW",
    "LFA1",
    "EKKO",
    "EKPO",
    "EKET",
    "MSEG",
)
