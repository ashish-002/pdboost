from dataclasses import dataclass


@dataclass
class Config:
    memory_limit: int = 1024 * 1024 * 1024  # 1 GB
    verbose: bool = True


_global_config = Config()


def get_config():
    return _global_config


def configure(memory_limit=None, verbose=None):
    if memory_limit is not None:
        _global_config.memory_limit = memory_limit
    if verbose is not None:
        _global_config.verbose = verbose
