import pandas as pd
from .base import BaseEngine


class PandasEngine(BaseEngine):
    def read_csv(self, filepath: str, **kwargs) -> pd.DataFrame:
        return pd.read_csv(filepath, **kwargs)

    def to_pandas(self, data_object: pd.DataFrame) -> pd.DataFrame:
        return data_object

    def get_row_count(self, data_object: pd.DataFrame) -> int:
        return len(data_object)

    def head(self, data_object: pd.DataFrame, n: int = 5) -> pd.DataFrame:
        return data_object.head(n)

    def read_json(self, filepath: str, **kwargs) -> pd.DataFrame:
        return pd.read_json(filepath, **kwargs)

    def read_excel(self, filepath: str, **kwargs) -> pd.DataFrame:
        return pd.read_excel(filepath, **kwargs)
