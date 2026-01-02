# File: src/pdboost/__init__.py

from .config import configure
from .core import read_csv, read_parquet, read_json, read_excel, AcceleratedDataFrame

__all__ = [
    "read_csv",
    "read_parquet",
    "read_json",
    "read_excel",
    "configure",
    "AcceleratedDataFrame",
]
