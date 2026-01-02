import pandas as pd
from typing import Any, List
from . import dispatcher, config

def get_config():
    return config.get_config()

# -----------------------------------------------------------------------------
# Helper Classes
# -----------------------------------------------------------------------------

class SQLCondition:
    def __init__(self, sql):
        self.sql = sql

class StringAccessor:
    """
    Proxies .str operations to SQL.
    Example: df['col'].str.contains('foo') -> "col LIKE '%foo%'"
    """
    def __init__(self, parent_name):
        self.name = parent_name

    def contains(self, pat, case=True, regex=False):
        if regex:
            return SQLCondition(f"regexp_matches({self.name}, '{pat}')")
        
        if not case:
            return SQLCondition(f"contains(LOWER({self.name}), '{pat.lower()}')")
        return SQLCondition(f"contains({self.name}, '{pat}')")

    def startswith(self, pat):
        return SQLCondition(f"prefix({self.name}, '{pat}')")

    def endswith(self, pat):
        return SQLCondition(f"suffix({self.name}, '{pat}')")
    
    def upper(self):
        return f"UPPER({self.name})"

    def lower(self):
        return f"LOWER({self.name})"

class AcceleratedSeries:
    def __init__(self, name):
        self.name = name

    @property
    def str(self):
        return StringAccessor(self.name)

    def __eq__(self, other):
        val = f"'{other}'" if isinstance(other, str) else str(other)
        return SQLCondition(f"{self.name} = {val}")

    def __ne__(self, other):
        val = f"'{other}'" if isinstance(other, str) else str(other)
        return SQLCondition(f"{self.name} != {val}")

    def __gt__(self, other):
        return SQLCondition(f"{self.name} > {other}")

    def __lt__(self, other):
        return SQLCondition(f"{self.name} < {other}")

    def __ge__(self, other):
        return SQLCondition(f"{self.name} >= {other}")

    def __le__(self, other):
        return SQLCondition(f"{self.name} <= {other}")

class PendingOperation:
    def __init__(self, name: str, args: tuple, kwargs: dict):
        self.name = name
        self.args = args
        self.kwargs = kwargs

    def run(self, df: Any) -> Any:
        attr = getattr(df, self.name)
        if callable(attr):
            return attr(*self.args, **self.kwargs)
        return attr

class DuckDBGroupByProxy:
    def __init__(self, relation, by, selection=None):
        self.rel = relation
        self.by = by
        self.selection = selection

    def __getitem__(self, key):
        if isinstance(key, str):
            new_selection = [key]
        elif isinstance(key, (list, tuple)):
            new_selection = list(key)
        else:
            raise TypeError(f"Column selection must be str or list, got {type(key)}")
        return DuckDBGroupByProxy(self.rel, self.by, new_selection)

    def _get_group_str(self):
        if isinstance(self.by, str):
            return self.by
        if isinstance(self.by, list):
            return ", ".join(self.by)
        return str(self.by)

    def _set_index_safe(self, df):
        # Handle Single String Key
        if isinstance(self.by, str):
            if self.by in df.columns:
                return df.set_index(self.by)
            if self.by.lower() in df.columns:
                return df.rename(columns={self.by.lower(): self.by}).set_index(self.by)
            return df

        # Handle List Keys (MultiIndex)
        if isinstance(self.by, list):
            missing = [col for col in self.by if col not in df.columns]
            if not missing:
                return df.set_index(self.by)

            rename_map = {}
            for col in missing:
                if col.lower() in df.columns:
                    rename_map[col.lower()] = col

            if rename_map:
                df = df.rename(columns=rename_map)
                if all(c in df.columns for c in self.by):
                    return df.set_index(self.by)

        return df

    def _get_aggs(self, func_name):
        numeric_types = [
            "TINYINT", "SMALLINT", "INTEGER", "BIGINT", "HUGEINT",
            "FLOAT", "DOUBLE", "DECIMAL", "REAL",
        ]
        aggs = []
        target_cols = self.selection if self.selection else self.rel.columns
        exclude_cols = self.by if isinstance(self.by, list) else [self.by]

        for name, dtype in zip(self.rel.columns, self.rel.types):
            if name not in target_cols:
                continue
            if name in exclude_cols:
                continue

            type_str = str(dtype).split("(")[0].upper()
            if type_str in numeric_types:
                aggs.append(f"{func_name}({name}) as {name}")
            else:
                if func_name in ["COUNT", "MIN", "MAX", "NUNIQUE"]:
                    aggs.append(f"{func_name}({name}) as {name}")

        if not aggs:
            if func_name == "COUNT":
                return "COUNT(*) as count"
            raise ValueError(f"No valid columns found for {func_name}.")
        return ", ".join(aggs)

    def agg(self, func=None, **kwargs):
        group_str = self._get_group_str()

        if isinstance(func, dict):
            aggs = []
            sql_map = {
                "mean": "AVG", "std": "STDDEV", "var": "VARIANCE",
                "sum": "SUM", "min": "MIN", "max": "MAX",
                "count": "COUNT", "nunique": "COUNT(DISTINCT ",
            }

            for col, operation in func.items():
                ops = operation if isinstance(operation, list) else [operation]
                for op in ops:
                    op_name = op if isinstance(op, str) else op.__name__
                    op_name = op_name.lower()

                    if op_name == "nunique":
                        expr = f"COUNT(DISTINCT {col})"
                    else:
                        sql_func = sql_map.get(op_name, op_name).upper()
                        expr = f"{sql_func}({col})"

                    alias = f"{col}_{op_name}" if len(ops) > 1 else col
                    aggs.append(f"{expr} as {alias}")

            agg_str = ", ".join(aggs)
            res = self.rel.aggregate(agg_str, group_str).df()
            return self._set_index_safe(res)

        if isinstance(func, str):
            method = getattr(self, func, None)
            if method:
                return method()

        raise NotImplementedError("Only dict syntax .agg({'col': 'func'}) is supported in accelerated mode.")

    def aggregate(self, func=None, **kwargs):
        return self.agg(func, **kwargs)

    def size(self):
        res = self.rel.aggregate("COUNT(*) as size", self._get_group_str()).df()
        return self._set_index_safe(res)["size"]

    def nunique(self):
        aggs = []
        target_cols = self.selection if self.selection else self.rel.columns
        exclude_cols = self.by if isinstance(self.by, list) else [self.by]

        for name in target_cols:
            if name in exclude_cols:
                continue
            aggs.append(f"COUNT(DISTINCT {name}) as {name}")

        agg_str = ", ".join(aggs)
        res = self.rel.aggregate(agg_str, self._get_group_str()).df()
        return self._set_index_safe(res)

    def mean(self, numeric_only=True):
        res = self.rel.aggregate(self._get_aggs("AVG"), self._get_group_str()).df()
        return self._set_index_safe(res)

    def sum(self, numeric_only=True):
        res = self.rel.aggregate(self._get_aggs("SUM"), self._get_group_str()).df()
        return self._set_index_safe(res)

    def min(self, numeric_only=True):
        res = self.rel.aggregate(self._get_aggs("MIN"), self._get_group_str()).df()
        return self._set_index_safe(res)

    def max(self, numeric_only=True):
        res = self.rel.aggregate(self._get_aggs("MAX"), self._get_group_str()).df()
        return self._set_index_safe(res)

    def count(self):
        if self.selection:
            agg_str = ", ".join([f"COUNT({col}) as {col}" for col in self.selection])
            res = self.rel.aggregate(agg_str, self._get_group_str()).df()
        else:
            res = self.rel.aggregate("COUNT(*)", self._get_group_str()).df()
        return self._set_index_safe(res)

class DuckDBRollingProxy:
    def __init__(self, relation, window, min_periods=None):
        self.rel = relation
        self.window = window
        self.min_periods = min_periods

    def _get_window_sql(self, func_name, numeric_only=True):
        preceding = self.window - 1
        window_clause = f"ROWS BETWEEN {preceding} PRECEDING AND CURRENT ROW"
        cols = []
        numeric_types = [
            "TINYINT", "SMALLINT", "INTEGER", "BIGINT", "HUGEINT",
            "FLOAT", "DOUBLE", "DECIMAL", "REAL",
        ]

        for name, dtype in zip(self.rel.columns, self.rel.types):
            type_str = str(dtype).split("(")[0].upper()
            if type_str in numeric_types:
                cols.append(f"{func_name}({name}) OVER ({window_clause}) as {name}")
            else:
                if not numeric_only:
                    cols.append(name)
        
        if not cols:
            raise ValueError(f"No numeric columns found for rolling {func_name}.")
        return f"SELECT {', '.join(cols)} FROM df_view"

    def mean(self, numeric_only=True):
        sql = self._get_window_sql("AVG", numeric_only)
        return self.rel.query("df_view", sql).df()

    def sum(self, numeric_only=True):
        sql = self._get_window_sql("SUM", numeric_only)
        return self.rel.query("df_view", sql).df()

# -----------------------------------------------------------------------------
# Accelerated DataFrame
# -----------------------------------------------------------------------------

class AcceleratedDataFrame:
    def __init__(self, data: Any, engine_type: str, pending_ops: List[PendingOperation] = None):
        self._data = data
        self._engine_type = engine_type
        self._pending_ops = pending_ops if pending_ops else []

    def __repr__(self):
        status = "Lazy" if self._pending_ops else "Ready"
        return f"AcceleratedDataFrame [{self._engine_type.upper()}] (Status: {status})"

    @property
    def shape(self):
        if self._pending_ops:
            if get_config().verbose:
                print("Warning: Accessing .shape triggers materialization due to pending operations.")
            return self.collect().shape

        if self._engine_type == "duckdb":
            return (dispatcher.duck.get_row_count(self._data), len(self._data.columns))
        return self._data.shape

    @property
    def columns(self):
        if self._pending_ops:
            return self.collect().columns
        return self._data.columns

    @property
    def iloc(self):
        return self.collect().iloc

    @property
    def loc(self):
        return self.collect().loc

    @property
    def dtypes(self):
        return self.collect().dtypes

    def __getitem__(self, key):
        if self._engine_type == "duckdb" and not self._pending_ops:
            if isinstance(key, str):
                return AcceleratedSeries(key)
            if isinstance(key, list):
                cols = ", ".join(key)
                return AcceleratedDataFrame(self._data.select(cols), "duckdb")
            if isinstance(key, SQLCondition):
                return AcceleratedDataFrame(self._data.filter(key.sql), "duckdb")

        return self._fallback_op("__getitem__", key)

    def __gt__(self, other):
        return self._fallback_op("__gt__", other)

    def __lt__(self, other):
        return self._fallback_op("__lt__", other)

    def __ge__(self, other):
        return self._fallback_op("__ge__", other)

    def __le__(self, other):
        return self._fallback_op("__le__", other)

    def __eq__(self, other):
        return self._fallback_op("__eq__", other)

    def __ne__(self, other):
        return self._fallback_op("__ne__", other)

    def copy(self, deep=True):
        return AcceleratedDataFrame(self._data, self._engine_type, list(self._pending_ops))

    def head(self, n=5):
        if self._engine_type == "duckdb":
            base = dispatcher.duck.head(self._data, n)
        elif self._engine_type == "polars":
            base = dispatcher.polars.head(self._data, n)
        else:
            base = self._data.head(n)

        for op in self._pending_ops:
            base = op.run(base)
        return base
    
    def describe(self, **kwargs):
        if self._engine_type == "duckdb" and not self._pending_ops:
            return self._data.describe().df()
        
        return self._fallback_op("describe", **kwargs).collect()
    
    def collect(self) -> pd.DataFrame:
        if get_config().verbose:
            print("Materializing dataframe...")

        if self._engine_type == "duckdb":
            base_df = dispatcher.duck.to_pandas(self._data)
        elif self._engine_type == "polars":
            base_df = dispatcher.polars.to_pandas(self._data)
        else:
            base_df = self._data

        current_df = base_df
        for op in self._pending_ops:
            args = []
            for arg in op.args:
                if isinstance(arg, AcceleratedDataFrame):
                    args.append(arg.collect())
                else:
                    args.append(arg)
            real_op = PendingOperation(op.name, tuple(args), op.kwargs)
            current_df = real_op.run(current_df)

        return current_df

    def value_counts(self, subset=None, normalize=False, sort=True, ascending=False, **kwargs):
        """
        Fast value_counts using DuckDB GroupBy.
        Note: Currently supports single column logic primarily.
        """
        if self._engine_type == "duckdb" and not self._pending_ops:
            
            # 1. Handle "subset" (The columns to count)
            target = subset if subset else self.columns
            if isinstance(target, str):
                target = [target]
            
            cols = ", ".join(target)
            
            # Construct Query
            query = f"SELECT {cols}, COUNT(*) as count FROM df_view GROUP BY {cols}"
            
            if sort:
                order = "ASC" if ascending else "DESC"
                query += f" ORDER BY count {order}"
                
            res = self._data.query("df_view", query).df()
            
            if normalize:
                total = self.shape[0] # Fast count
                res['proportion'] = res['count'] / total
                return res[['proportion']] # Return mostly matching pandas structure
                
            return res.set_index(target)

        return self._fallback_op("value_counts", subset=subset, normalize=normalize, sort=sort, ascending=ascending, **kwargs)

    def drop_duplicates(self, subset=None, keep='first', **kwargs):
        """
        Deduplicates data using SQL DISTINCT.
        """
        if self._engine_type == "duckdb" and not self._pending_ops:
            if keep not in ['first', False]:
                return self._fallback_op("drop_duplicates", subset=subset, keep=keep, **kwargs)

            if subset:
                pass 
            else:
                # DISTINCT *
                return AcceleratedDataFrame(self._data.distinct(), "duckdb")
        
        return self._fallback_op("drop_duplicates", subset=subset, keep=keep, **kwargs)

    def rename(self, columns=None, **kwargs):
        """
        Renames columns using DuckDB projection (SELECT a AS b).
        """
        if self._engine_type == "duckdb" and not self._pending_ops and columns:
            # Generate the SELECT list
            new_cols = []
            for col in self.columns:
                if col in columns:
                    new_cols.append(f"{col} AS {columns[col]}")
                else:
                    new_cols.append(col)
            
            query = "SELECT " + ", ".join(new_cols) + " FROM df_view"
            return AcceleratedDataFrame(self._data.query("df_view", query), "duckdb")

        return self._fallback_op("rename", columns=columns, **kwargs)

    def astype(self, dtype, copy=True, errors='raise'):
        """
        Casts columns to new types using SQL CAST.
        Usage: df.astype({'price': 'FLOAT'})
        """
        if self._engine_type == "duckdb" and not self._pending_ops and isinstance(dtype, dict):
            selects = []
            for col in self.columns:
                if col in dtype:
                    target_type = dtype[col].upper()
                    # Map pandas types to SQL types roughly
                    type_map = {'INT': 'INTEGER', 'STR': 'VARCHAR', 'FLOAT': 'DOUBLE', 'OBJECT': 'VARCHAR'}
                    for k, v in type_map.items():
                        if k in target_type:
                            target_type = v
                    
                    selects.append(f"CAST({col} AS {target_type}) AS {col}")
                else:
                    selects.append(col)
            
            query = "SELECT " + ", ".join(selects) + " FROM df_view"
            return AcceleratedDataFrame(self._data.query("df_view", query), "duckdb")
            
        return self._fallback_op("astype", dtype=dtype, copy=copy, errors=errors)

    def sample(self, n=None, frac=None, replace=False, random_state=None, **kwargs):
        """
        Returns a random sample using DuckDB's fast reservoir sampling.
        """
        if self._engine_type == "duckdb" and not self._pending_ops:
            if replace: 
                return self._fallback_op("sample", n=n, frac=frac, **kwargs)
            
            if n:
                query = f"SELECT * FROM df_view USING SAMPLE {n} ROWS"
            elif frac:
                percent = int(frac * 100)
                query = f"SELECT * FROM df_view USING SAMPLE {percent}%"
            else:
                return self

            if random_state:
                query += f" (REPEATABLE {random_state})"
                
            return AcceleratedDataFrame(self._data.query("df_view", query), "duckdb")

        return self._fallback_op("sample", n=n, frac=frac, **kwargs)

    def to_pandas(self):
        return self.collect()

    def groupby(self, by, **kwargs):
        if self._engine_type == "duckdb" and not self._pending_ops:
            return DuckDBGroupByProxy(self._data, by)
        return self._fallback_op("groupby", by, **kwargs)

    def rolling(self, window, min_periods=None, **kwargs):
        if self._engine_type == "duckdb" and not self._pending_ops:
            return DuckDBRollingProxy(self._data, window, min_periods)
        return self._fallback_op("rolling", window, min_periods=min_periods, **kwargs)

    def to_parquet(self, path: str, **kwargs):
        if self._engine_type == "duckdb" and not self._pending_ops:
            self._data.write_parquet(path, **kwargs)
            return

        if get_config().verbose:
            print("Materializing before Parquet write due to pending operations or non-DuckDB engine.")
        self.collect().to_parquet(path, **kwargs)

    def pivot_table(self, values=None, index=None, columns=None, aggfunc="mean", **kwargs):
        if self._engine_type == "duckdb" and not self._pending_ops:
            if not values or not index or not columns:
                return self._fallback_op("pivot_table", values=values, index=index, columns=columns, aggfunc=aggfunc, **kwargs)

            agg_map = {
                "mean": "AVG", "sum": "SUM", "count": "COUNT",
                "min": "MIN", "max": "MAX",
            }
            sql_agg = agg_map.get(aggfunc, aggfunc).upper()
            query = f"PIVOT df_view ON {columns} USING {sql_agg}({values}) GROUP BY {index}"
            try:
                return self._data.query("df_view", query).df()
            except Exception:
                pass 
                
        return self._fallback_op("pivot_table", values=values, index=index, columns=columns, aggfunc=aggfunc, **kwargs)

    def fillna(self, value=None, method=None, axis=None, limit=None, **kwargs):
        if self._engine_type == "duckdb" and not self._pending_ops and axis != 1:
            if value is not None:
                cols = []
                for name in self._data.columns:
                    val_str = f"'{value}'" if isinstance(value, str) else str(value)
                    cols.append(f"COALESCE({name}, {val_str}) as {name}")
                sql = f"SELECT {', '.join(cols)} FROM df_view"
                return AcceleratedDataFrame(self._data.query("df_view", sql), "duckdb")

            if method == "ffill" or method == "pad":
                cols = []
                for name in self._data.columns:
                    cols.append(f"LAST_VALUE({name} IGNORE NULLS) OVER (ROWS UNBOUNDED PRECEDING) as {name}")
                sql = f"SELECT {', '.join(cols)} FROM df_view"
                return AcceleratedDataFrame(self._data.query("df_view", sql), "duckdb")

        return self._fallback_op("fillna", value=value, method=method, axis=axis, limit=limit, **kwargs)

    def merge(self, other, **kwargs):
        # Pending ops require materialization
        if self._pending_ops or (isinstance(other, AcceleratedDataFrame) and other._pending_ops):
            if get_config().verbose:
                print("Warning: Materializing before merge due to pending operations.")
            left_df = self.collect()
            right_df = other.collect() if hasattr(other, "collect") else other
            return AcceleratedDataFrame(pd.merge(left_df, right_df, **kwargs), "pandas")

        if self._engine_type == "duckdb":
            strategy = dispatcher.determine_op_strategy("merge", "duckdb")
            if strategy == "duckdb":
                conn = dispatcher.duck.conn
                try:
                    self._data.create_view("tbl_left", replace=True)
                    if isinstance(other, AcceleratedDataFrame) and other._engine_type == "duckdb":
                        other._data.create_view("tbl_right", replace=True)
                    else:
                        real_other = other.to_pandas() if hasattr(other, "to_pandas") else other
                        conn.register("tbl_right", real_other)

                    on_col = kwargs.get("on")
                    left_on = kwargs.get("left_on")
                    right_on = kwargs.get("right_on")

                    condition = ""
                    if on_col:
                        condition = f"tbl_left.{on_col} = tbl_right.{on_col}"
                    elif left_on and right_on:
                        condition = f"tbl_left.{left_on} = tbl_right.{right_on}"
                    else:
                        return self._fallback_merge(other, **kwargs)

                    how_arg = kwargs.get("how", "inner").lower()
                    sql_join_map = {
                        "inner": "INNER", "left": "LEFT", "right": "RIGHT",
                        "outer": "FULL OUTER", "cross": "CROSS",
                    }
                    sql_join_type = sql_join_map.get(how_arg, "INNER")

                    query = f"SELECT * FROM tbl_left {sql_join_type} JOIN tbl_right ON {condition}"
                    return AcceleratedDataFrame(conn.sql(query), "duckdb")

                except Exception as e:
                    try:
                        conn.execute("ROLLBACK")
                    except Exception:
                        pass
                    if get_config().verbose:
                        print(f"DuckDB merge failed, falling back to Pandas: {e}")

        return self._fallback_merge(other, **kwargs)

    def _fallback_merge(self, other, **kwargs):
        left = self.collect()
        right = other.collect() if hasattr(other, "collect") else other
        return AcceleratedDataFrame(pd.merge(left, right, **kwargs), "pandas")

    def to_csv(self, path: str, chunksize: int = 100_000, **kwargs):
        first_chunk = True
        if self._engine_type == "duckdb":
            arrow_reader = self._data.fetch_arrow_reader(batch_size=chunksize)
            while True:
                try:
                    batch = arrow_reader.read_next_batch()
                    pdf = batch.to_pandas()
                    for op in self._pending_ops:
                        pdf = op.run(pdf)

                    mode = "w" if first_chunk else "a"
                    pdf.to_csv(path, mode=mode, header=first_chunk, index=False, **kwargs)
                    first_chunk = False
                except StopIteration:
                    break
                except Exception as e:
                    raise e
        else:
            self.collect().to_csv(path, **kwargs)

    def _fallback_op(self, name, *args, **kwargs):
        new_op = PendingOperation(name, args, kwargs)
        return AcceleratedDataFrame(self._data, self._engine_type, self._pending_ops + [new_op])

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(f"'{type(self).__name__}' object has no attribute '{name}'")
        
        def wrapper(*args, **kwargs):
            return self._fallback_op(name, *args, **kwargs)
        return wrapper

# -----------------------------------------------------------------------------
# Public API
# -----------------------------------------------------------------------------

def read_csv(filepath: str, **kwargs):
    strategy = dispatcher.determine_load_strategy(filepath)
    if get_config().verbose:
        print(f"Loading {filepath} via {strategy.upper()}")
        
    if strategy == "duckdb":
        return AcceleratedDataFrame(dispatcher.duck.read_csv(filepath, **kwargs), "duckdb")
    if strategy == "polars":
        return AcceleratedDataFrame(dispatcher.polars.read_csv(filepath, **kwargs), "polars")
    return AcceleratedDataFrame(dispatcher.pandas.read_csv(filepath, **kwargs), "pandas")

def read_parquet(filepath: str, **kwargs):
    strategy = dispatcher.determine_load_strategy(filepath)
    if get_config().verbose:
        print(f"Loading {filepath} via {strategy.upper()}")

    if strategy == "duckdb":
        return AcceleratedDataFrame(dispatcher.duck.read_parquet(filepath, **kwargs), "duckdb")
    if strategy == "polars":
        return AcceleratedDataFrame(dispatcher.polars.read_parquet(filepath, **kwargs), "polars")
    return AcceleratedDataFrame(dispatcher.pandas.read_parquet(filepath, **kwargs), "pandas")

def read_json(filepath: str, **kwargs):
    strategy = dispatcher.determine_load_strategy(filepath)
    if get_config().verbose:
        print(f"Loading {filepath} via {strategy.upper()}")

    if strategy == "duckdb":
        return AcceleratedDataFrame(dispatcher.duck.read_json(filepath, **kwargs), "duckdb")
    return AcceleratedDataFrame(dispatcher.pandas.read_json(filepath, **kwargs), "pandas")

def read_excel(filepath: str, **kwargs):
    return AcceleratedDataFrame(dispatcher.pandas.read_excel(filepath, **kwargs), "pandas")