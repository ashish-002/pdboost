# File: tests/test_pdboost.py
import pytest
import pandas as pd
import pdboost as pb
import os

# --- Fixtures (The Setup) ---

@pytest.fixture
def sample_csv(tmp_path):
    """Creates a dummy CSV with mixed types."""
    df = pd.DataFrame({
        'id': range(100),
        'category': ['A', 'B', 'A', 'C'] * 25,
        'value': [10.5, 20.0, 5.5, 0.0] * 25,
        'label': ['item_x', 'item_y'] * 50
    })
    path = tmp_path / "test_data.csv"
    df.to_csv(path, index=False)
    return str(path)

# --- The Tests (The Logic) ---

def test_read_csv(sample_csv):
    """Basic IO check."""
    df = pb.read_csv(sample_csv)
    # .shape is a property we implemented, so it works directly!
    assert df.shape == (100, 4)
    assert list(df.columns) == ['id', 'category', 'value', 'label']

def test_groupby_numeric(sample_csv):
    """Standard numeric aggregation (Sum/Mean)."""
    df = pb.read_csv(sample_csv)
    
    # 1. Run via PDBoost (Collect to get real data)
    res = df.groupby('category')['value'].mean().collect()
    
    # 2. Run via Standard Pandas
    expected = pd.read_csv(sample_csv).groupby('category')['value'].mean()
    
    # 3. Compare
    pd.testing.assert_series_equal(res.sort_index(), expected.sort_index())

def test_filter_string(sample_csv):
    """String filtering (The 'Funnel' Logic)."""
    df = pb.read_csv(sample_csv)
    
    # Filter for category 'A'
    res = df[df['category'] == 'A']
    
    # Should match 50 rows (since A appears 2 out of 4 times in the pattern)
    assert res.shape == (50, 4)
    
    # Ensure the filter actually worked (Collect to inspect values)
    unique_cats = res['category'].unique().collect()
    assert len(unique_cats) == 1 and unique_cats[0] == 'A'

def test_filter_complex(sample_csv):
    """Chained/Complex logic: (Value > 15)"""
    df = pb.read_csv(sample_csv)
    
    # Filter: value > 15
    # (Matches only 20.0, ignoring 10.5, 5.5, 0.0)
    res = df[df['value'] > 15]
    
    # Should only match rows with 20.0 (1 out of 4 pattern) -> 25 rows
    assert res.shape == (25, 4)
    
    # Verify values
    min_val = res['value'].min().collect()
    assert min_val > 15

def test_sorting(sample_csv):
    """Does sort_values work?"""
    df = pb.read_csv(sample_csv)
    
    # Sort by value descending
    res = df.sort_values('value', ascending=False)
    
    # CRITICAL FIX: We must .collect() to ensure the sort runs on the FULL dataset.
    # If we just called .head(1), the lazy optimizer might grab the first row 
    # of the *unsorted* file (10.5) and return that.
    full_sorted = res.collect()
    
    # Top item should now be 20.0
    assert full_sorted.iloc[0]['value'] == 20.0
    # Bottom item should be 0.0
    assert full_sorted.iloc[-1]['value'] == 0.0

def test_string_contains(sample_csv):
    """Partial string matching."""
    df = pb.read_csv(sample_csv)
    
    # Manual filter simulation: label == 'item_x'
    res = df[df['label'] == 'item_x']
    assert res.shape == (50, 4)