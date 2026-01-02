import polars as pl
import pandas as pd
from .base import BaseEngine

class PolarsEngine(BaseEngine):
    def read_csv(self, filepath: str, **kwargs) -> pl.LazyFrame:
        return pl.scan_csv(filepath)

    def to_pandas(self, data_object: pl.LazyFrame) -> pd.DataFrame:
        return data_object.collect().to_pandas()

    def get_row_count(self, data_object: pl.LazyFrame) -> int:
        return data_object.select(pl.count()).collect().item()

    def head(self, data_object: pl.LazyFrame, n: int = 5) -> pd.DataFrame:
        return data_object.limit(n).collect().to_pandas()

    def read_parquet(self, filepath: str, **kwargs) -> pl.LazyFrame:
        """
        Added for consistency with Core API.
        """
        return pl.scan_parquet(filepath, **kwargs)

    def execute_groupby(self, lf: pl.LazyFrame, by, agg_func: str):
        op = None
        if agg_func == "mean":
            op = pl.all().mean()
        elif agg_func == "sum":
            op = pl.all().sum()
        elif agg_func == "min":
            op = pl.all().min()
        elif agg_func == "max":
            op = pl.all().max()
        elif agg_func == "count":
            op = pl.all().count()

        if op is None:
            raise ValueError(f"Unsupported polars agg: {agg_func}")

        return lf.group_by(by).agg(op)