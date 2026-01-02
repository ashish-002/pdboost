import duckdb
import pandas as pd
from .base import BaseEngine

class DuckDBEngine(BaseEngine):
    def __init__(self):
        self.conn = duckdb.connect(database=":memory:")

    def read_csv(self, filepath: str, **kwargs) -> duckdb.DuckDBPyRelation:
        """
        Uses DuckDB's ultra-fast parallel CSV reader.       
        Returns a lazy DuckDB Relation.
        """
        limit = kwargs.pop('nrows', None)
        rel = self.conn.read_csv(filepath, **kwargs)
        if limit is not None:
            return rel.limit(limit)
        
        return rel

    def to_pandas(self, data_object: duckdb.DuckDBPyRelation) -> pd.DataFrame:
        """
        Materializes the DuckDB relation into a Pandas DataFrame.
        """
        return data_object.df()

    def read_parquet(self, filepath: str, **kwargs) -> duckdb.DuckDBPyRelation:
        """
        Reads Parquet files using DuckDB.
        Supports glob patterns like "folder/*.parquet" automatically.
        """
        return self.conn.read_parquet(filepath, **kwargs)

    def read_json(self, filepath: str, **kwargs) -> duckdb.DuckDBPyRelation:
        return self.conn.read_json_auto(filepath, **kwargs)

    def get_row_count(self, data_object: duckdb.DuckDBPyRelation) -> int:
        return data_object.count("*").fetchone()[0]

    def head(self, data_object: duckdb.DuckDBPyRelation, n: int = 5) -> pd.DataFrame:
        return data_object.limit(n).df()

    def query(self, sql_query: str) -> duckdb.DuckDBPyRelation:
        """Direct SQL execution for complex operations"""
        return self.conn.sql(sql_query)

    def execute_groupby(self, rel: duckdb.DuckDBPyRelation, by, agg_func: str):
        """
        Executes groupby on DuckDB relation.
        """
        rel.create_view("tmp_agg_view", replace=True)

        if agg_func == "count":
            return self.conn.sql(
                f"SELECT {by}, COUNT(*) FROM tmp_agg_view GROUP BY {by}"
            )

        return rel.aggregate(f"{agg_func}(*)", by)

        raise NotImplementedError("Complex DuckDB inference not built for MVP")