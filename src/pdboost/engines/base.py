from abc import ABC, abstractmethod
from typing import Any

class BaseEngine(ABC):
    """
    Abstract Base Class for all Execution Engines.
    Ensures consistent API for DuckDB, Polars, and Pandas implementations.
    """

    @abstractmethod
    def read_csv(self, filepath: str, **kwargs) -> Any:
        """Read a CSV file and return the engine-specific data object."""
        pass

    @abstractmethod
    def to_pandas(self, data_object: Any) -> Any:
        """Materialize the engine-specific object to a standard Pandas DataFrame."""
        pass

    @abstractmethod
    def get_row_count(self, data_object: Any) -> int:
        """Efficiently return row count without full scan if possible."""
        pass

    @abstractmethod
    def head(self, data_object: Any, n: int = 5) -> Any:
        """Return the first n rows as a Pandas DataFrame."""
        pass