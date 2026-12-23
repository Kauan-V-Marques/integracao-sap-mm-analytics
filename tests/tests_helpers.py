from pathlib import Path

from mini_dataset import write_mini_dataset


def write_mini_with(tmp_path: Path, stock_override: dict[str, float] | None = None) -> Path:
    return write_mini_dataset(tmp_path / "raw", stock_override=stock_override)
