"""HP2-0.1-B-T01: Verification for the 3 non-leaky business showcase CSVs."""

from pathlib import Path
import pandas as pd
import pytest

from services.automl_service import run_automl_pipeline


SHOWCASE_DIR = (
    Path(__file__).resolve().parent.parent
    / "backend"
    / "scripts"
    / "ce_demo_data"
    / "showcase_csvs"
)

SHOWCASE_CASES = [
    ("retail_subscription_churn.csv", "classification", "churned"),
    ("clinic_appointment_noshows.csv", "classification", "no_show"),
    ("saas_expansion_pipeline.csv", "regression", "expansion_arr_usd"),
]


@pytest.mark.parametrize("filename,problem_type,target_col", SHOWCASE_CASES)
def test_showcase_csv_loads_and_scores_without_leakage(
    filename: str, problem_type: str, target_col: str
):
    csv_path = SHOWCASE_DIR / filename
    assert csv_path.exists(), f"Missing showcase CSV: {csv_path}"

    df = pd.read_csv(csv_path)
    assert len(df) >= 400
    assert target_col in df.columns
    assert df[target_col].isna().sum() == 0

    # Ensure no numeric feature is near-collinear/tautological with the target (|r| >= 0.95).
    numeric_cols = df.select_dtypes(include="number").columns.tolist()
    for col in numeric_cols:
        if col == target_col:
            continue
        corr = abs(df[col].corr(df[target_col]))
        assert corr < 0.95, f"Potential leakage in {filename}: {col} corr={corr:.4f}"

    features = [c for c in df.columns if c != target_col]
    result = run_automl_pipeline(
        df,
        {
            "problem_type": problem_type,
            "target_column": target_col,
            "feature_columns": features,
        },
    )

    best_model = result.get("best_model")
    assert best_model is not None, f"AutoML failed on {filename}: {result}"

    score = float(best_model["test_score"])
    assert 0.76 <= score <= 0.88, (
        f"{filename} holdout test_score={score:.4f} outside realistic [0.76, 0.88] band"
    )
