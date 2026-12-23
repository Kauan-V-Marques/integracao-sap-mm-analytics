from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from mini_dataset import write_mini_dataset  # noqa: E402

from sap_mm.etl import run_etl  # noqa: E402
from sap_mm.generate import generate, write_csv  # noqa: E402


@pytest.fixture(scope="session")
def generated_tables():
    return generate(seed=2026)


@pytest.fixture(scope="session")
def generated_con(generated_tables, tmp_path_factory):
    raw = tmp_path_factory.mktemp("raw")
    write_csv(generated_tables, raw)
    con = run_etl(raw)
    yield con
    con.close()


@pytest.fixture
def mini_raw(tmp_path):
    return write_mini_dataset(tmp_path / "raw")


@pytest.fixture
def mini_con(mini_raw):
    con = run_etl(mini_raw)
    yield con
    con.close()
