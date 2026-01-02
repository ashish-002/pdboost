import os
from . import config
from .engines.duckdb_eng import DuckDBEngine
from .engines.polars_eng import PolarsEngine
from .engines.pandas_eng import PandasEngine

duck = DuckDBEngine()
polars = PolarsEngine()
pandas = PandasEngine()

def determine_load_strategy(filepath: str) -> str:
    """
    Decides whether to use DuckDB, Polars, or Pandas
    based on file size vs available RAM.
    """
    conf = config.get_config()

    if "*" in filepath or "?" in filepath:
        return "duckdb"

    try:
        file_size = os.path.getsize(filepath)
    except OSError:
        return "pandas"

    if file_size > conf.memory_limit:
        return "duckdb"

    return "pandas"

def determine_op_strategy(operation: str, current_engine: str) -> str:
    """
    Decides execution path for operations (merge, groupby).
    """
    if current_engine == "duckdb":
        return "duckdb"
    
    return "pandas"