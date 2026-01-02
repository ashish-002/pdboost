import os
from setuptools import setup, find_packages

long_description = ""
if os.path.exists("README.md"):
    with open("README.md", "r", encoding="utf-8") as f:
        long_description = f.read()

setup(
    name="pdboost",
    version="0.1.2",
    description="A drop-in accelerator for Pandas using DuckDB (Zero-Copy).",
    long_description=long_description,
    long_description_content_type="text/markdown",
    author="Ashish",
    url="https://github.com/ashish-002/pdboost",
    packages=find_packages(where="src"),
    package_dir={"": "src"},
    install_requires=[
        "pandas>=1.5.0",
        "duckdb>=0.9.0",
        "polars>=0.19.0",
    ],
    classifiers=[
        "Programming Language :: Python :: 3",
        "License :: OSI Approved :: MIT License",
        "Operating System :: OS Independent",
    ],
    python_requires='>=3.8',
)