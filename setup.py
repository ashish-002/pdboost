from setuptools import setup, find_packages

setup(
    name="pdboost",
    version="0.1.0",
    description="A drop-in accelerator for Pandas using DuckDB (Zero-Copy).",
    long_description=open("README.md").read() if "README.md" in open(".").read() else "",
    long_description_content_type="text/markdown",
    author="Ashish",
    url="https://github.com/ashish/pdboost",  # Update with your actual URL later
    packages=find_packages(where="src"),
    package_dir={"": "src"},
    install_requires=[
        "pandas>=1.5.0",
        "duckdb>=0.9.0",
        # "polars>=0.19.0", # Optional dependency
    ],
    classifiers=[
        "Programming Language :: Python :: 3",
        "License :: OSI Approved :: MIT License",
        "Operating System :: OS Independent",
    ],
    python_requires='>=3.8',
)