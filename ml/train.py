"""Credit scoring model training pipeline.

Trains on the Kaggle "Give Me Some Credit" dataset (ml/data/cs-training.csv).
If the Kaggle file is absent, generates a statistically similar synthetic
dataset so the full platform works end-to-end out of the box.

Steps: cleaning -> feature engineering -> imbalance handling -> tuning with
cross-validation -> model comparison (Logistic Regression vs Gradient
Boosting) -> evaluation -> artifact export for the API.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)
from sklearn.model_selection import (
    RandomizedSearchCV,
    StratifiedKFold,
    train_test_split,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parent
DATA_PATH = ROOT / "data" / "cs-training.csv"
ARTIFACT_DIR = ROOT / "artifacts"
RANDOM_STATE = 42

RAW_COLS = [
    "RevolvingUtilizationOfUnsecuredLines",
    "age",
    "NumberOfTime30-59DaysPastDueNotWorse",
    "DebtRatio",
    "MonthlyIncome",
    "NumberOfOpenCreditLinesAndLoans",
    "NumberOfTimes90DaysLate",
    "NumberRealEstateLoansOrLines",
    "NumberOfTime60-89DaysPastDueNotWorse",
    "NumberOfDependents",
]


def load_data() -> tuple[pd.DataFrame, str]:
    if DATA_PATH.exists():
        df = pd.read_csv(DATA_PATH, index_col=0)
        missing = {"SeriousDlqin2yrs", *RAW_COLS} - set(df.columns)
        if missing or df["SeriousDlqin2yrs"].isna().any():
            # cs-test.csv has the same columns but no answers to learn from
            raise SystemExit(f"{DATA_PATH} is not the labelled cs-training.csv"
                             + (f" (missing {sorted(missing)})" if missing else ""))
        return df, "kaggle:give-me-some-credit"
    print(f"[warn] {DATA_PATH} not found - generating synthetic GMSC-like data.")
    print("       Get the real dataset with: python ml/fetch_data.py")
    return synthesize_gmsc(n=60_000), "synthetic-gmsc-fallback"


def synthesize_gmsc(n: int) -> pd.DataFrame:
    """Synthetic dataset matching GMSC schema and rough marginal distributions,
    with a latent risk factor so features carry real signal."""
    rng = np.random.default_rng(RANDOM_STATE)
    risk = rng.beta(2, 8, n)  # latent default propensity, skewed low

    age = np.clip(rng.normal(52 - 15 * risk, 14), 21, 95).astype(int)
    util = np.clip(rng.beta(1.2, 6, n) + risk * rng.uniform(0, 0.9, n), 0, 1.3)
    # sprinkle the famous garbage values the real dataset has
    junk_util = rng.random(n) < 0.002
    util[junk_util] = rng.uniform(100, 50000, junk_util.sum())

    late_30 = rng.poisson(risk * 2.2)
    late_60 = rng.poisson(risk * 0.9)
    late_90 = rng.poisson(risk * 1.1)
    for arr in (late_30, late_60, late_90):  # 96/98 sentinel junk
        junk = rng.random(n) < 0.003
        arr[junk] = rng.choice([96, 98], junk.sum())

    income = np.round(rng.lognormal(8.6 - 0.5 * risk, 0.75)).clip(0, 3_000_000)
    income_missing = rng.random(n) < 0.198
    income = income.astype(float)
    income[income_missing] = np.nan

    debt_ratio = np.abs(rng.normal(0.35 + risk, 0.3))
    debt_ratio[income_missing] = rng.uniform(0, 5000, income_missing.sum())

    open_lines = rng.poisson(8 - 3 * risk).clip(0, 58)
    re_loans = rng.poisson(1.0, n).clip(0, 25)
    deps = rng.poisson(0.8, n).astype(float)
    deps[rng.random(n) < 0.026] = np.nan

    logit = -3.2 + 6.0 * risk + 0.8 * np.clip(util, 0, 1.3) + 0.25 * np.minimum(late_90, 5)
    y = (rng.random(n) < 1 / (1 + np.exp(-logit))).astype(int)

    return pd.DataFrame(
        {
            "SeriousDlqin2yrs": y,
            "RevolvingUtilizationOfUnsecuredLines": util,
            "age": age,
            "NumberOfTime30-59DaysPastDueNotWorse": late_30,
            "DebtRatio": debt_ratio,
            "MonthlyIncome": income,
            "NumberOfOpenCreditLinesAndLoans": open_lines,
            "NumberOfTimes90DaysLate": late_90,
            "NumberRealEstateLoansOrLines": re_loans,
            "NumberOfTime60-89DaysPastDueNotWorse": late_60,
            "NumberOfDependents": deps,
        }
    )


PAST_DUE_COLS = [
    "NumberOfTime30-59DaysPastDueNotWorse",
    "NumberOfTime60-89DaysPastDueNotWorse",
    "NumberOfTimes90DaysLate",
]


def fit_cleaning(train: pd.DataFrame) -> dict:
    """Fill-in values and caps, learned from training rows only so the
    held-out rows cannot influence them."""
    return {
        "past_due_max": {c: train.loc[train[c] < 90, c].max() for c in PAST_DUE_COLS},
        "median_income": train["MonthlyIncome"].median(),
        "debt_ratio_cap": train["DebtRatio"].quantile(0.975),
    }


def clean(df: pd.DataFrame, fitted: dict) -> pd.DataFrame:
    df = df.copy()
    # 96/98 in past-due columns are data-entry sentinels, not real counts
    for col, highest in fitted["past_due_max"].items():
        df.loc[df[col] >= 90, col] = highest
    # utilization is a ratio; >10 is junk (values in the thousands exist)
    df["RevolvingUtilizationOfUnsecuredLines"] = df[
        "RevolvingUtilizationOfUnsecuredLines"
    ].clip(upper=10)
    # missing values: median income, zero dependents
    df["IncomeMissing"] = df["MonthlyIncome"].isna().astype(int)
    df["MonthlyIncome"] = df["MonthlyIncome"].fillna(fitted["median_income"])
    df["NumberOfDependents"] = df["NumberOfDependents"].fillna(0)
    # debt ratio is absolute debt when income is missing -> cap
    df["DebtRatio"] = df["DebtRatio"].clip(upper=fitted["debt_ratio_cap"])
    return df


def engineer(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["TotalPastDue"] = (
        df["NumberOfTime30-59DaysPastDueNotWorse"]
        + df["NumberOfTime60-89DaysPastDueNotWorse"]
        + df["NumberOfTimes90DaysLate"]
    )
    df["HasPastDue"] = (df["TotalPastDue"] > 0).astype(int)
    df["LogIncome"] = np.log1p(df["MonthlyIncome"])
    df["IncomePerDependent"] = df["MonthlyIncome"] / (df["NumberOfDependents"] + 1)
    df["CreditLinesPerAge"] = df["NumberOfOpenCreditLinesAndLoans"] / df["age"]
    df["MonthlyDebt"] = df["DebtRatio"] * df["MonthlyIncome"]
    return df


FEATURES = RAW_COLS + [
    "IncomeMissing",
    "TotalPastDue",
    "HasPastDue",
    "LogIncome",
    "IncomePerDependent",
    "CreditLinesPerAge",
    "MonthlyDebt",
]


# Directions a credit score must respect: more missed payments or utilization can
# never lower the predicted risk, and more income can never raise it.
MONOTONIC = {
    "RevolvingUtilizationOfUnsecuredLines": 1,
    **{c: 1 for c in PAST_DUE_COLS},
    "TotalPastDue": 1,
    "HasPastDue": 1,
    "MonthlyIncome": -1,
    "LogIncome": -1,
    "IncomePerDependent": -1,
}


def evaluate(name, model, X_test, y_test) -> dict:
    proba = model.predict_proba(X_test)[:, 1]
    pred = (proba >= 0.5).astype(int)
    fpr, tpr, _ = roc_curve(y_test, proba)
    # thin ROC points for the dashboard
    idx = np.linspace(0, len(fpr) - 1, 100).astype(int)
    t0 = time.perf_counter()
    for _ in range(200):
        model.predict_proba(X_test.iloc[[0]])
    single_ms = (time.perf_counter() - t0) / 200 * 1000
    return {
        "name": name,
        "roc_auc": round(float(roc_auc_score(y_test, proba)), 4),
        "precision": round(float(precision_score(y_test, pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_test, pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_test, pred, zero_division=0)), 4),
        "confusion_matrix": confusion_matrix(y_test, pred).tolist(),
        "roc_points": [[round(float(f), 4), round(float(t), 4)] for f, t in zip(fpr[idx], tpr[idx])],
        "single_row_inference_ms": round(single_ms, 3),
    }


def main() -> None:
    ARTIFACT_DIR.mkdir(exist_ok=True)
    df, source = load_data()
    print(f"[data] {len(df):,} rows from {source}, default rate "
          f"{df['SeriousDlqin2yrs'].mean():.2%}")

    # exact copies could land on both sides of the split and flatter the results
    df = df.drop_duplicates()
    df = df[df["age"] >= 18]
    y = df["SeriousDlqin2yrs"]
    train, test, y_train, y_test = train_test_split(
        df, y, test_size=0.2, stratify=y, random_state=RANDOM_STATE
    )
    fitted = fit_cleaning(train)
    X_train = engineer(clean(train, fitted))[FEATURES]
    X_test = engineer(clean(test, fitted))[FEATURES]
    cv = StratifiedKFold(n_splits=3, shuffle=True, random_state=RANDOM_STATE)

    # --- Logistic Regression (class_weight handles imbalance) ---
    lr_pipe = Pipeline(
        [("scaler", StandardScaler()),
         ("clf", LogisticRegression(max_iter=2000, class_weight="balanced"))]
    )
    lr_search = RandomizedSearchCV(
        lr_pipe,
        {"clf__C": np.logspace(-3, 2, 20)},
        n_iter=8, scoring="roc_auc", cv=cv, random_state=RANDOM_STATE, n_jobs=-1,
    )
    print("[train] tuning Logistic Regression...")
    lr_search.fit(X_train, y_train)

    # --- Gradient Boosting (histogram-based, fast inference) ---
    neg, pos = np.bincount(y_train)
    gb = HistGradientBoostingClassifier(
        random_state=RANDOM_STATE, class_weight={0: 1.0, 1: neg / pos},
        monotonic_cst=MONOTONIC,
    )
    gb_search = RandomizedSearchCV(
        gb,
        {
            "learning_rate": [0.03, 0.06, 0.1, 0.2],
            "max_leaf_nodes": [15, 31, 63],
            "max_iter": [100, 200, 300],
            "min_samples_leaf": [20, 50, 100],
            "l2_regularization": [0.0, 0.1, 1.0],
        },
        n_iter=12, scoring="roc_auc", cv=cv, random_state=RANDOM_STATE, n_jobs=-1,
    )
    print("[train] tuning Gradient Boosting...")
    gb_search.fit(X_train, y_train)

    results = [
        evaluate("logistic_regression", lr_search.best_estimator_, X_test, y_test),
        evaluate("gradient_boosting", gb_search.best_estimator_, X_test, y_test),
    ]
    for r in results:
        print(f"[eval] {r['name']}: AUC={r['roc_auc']} P={r['precision']} "
              f"R={r['recall']} F1={r['f1']} infer={r['single_row_inference_ms']}ms")

    best_idx = int(np.argmax([r["roc_auc"] for r in results]))
    best_model = [lr_search.best_estimator_, gb_search.best_estimator_][best_idx]
    best = results[best_idx]
    print(f"[select] production model: {best['name']} (AUC {best['roc_auc']})")

    print("[eval] computing permutation feature importance...")
    sample = X_test.sample(min(4000, len(X_test)), random_state=RANDOM_STATE)
    perm = permutation_importance(
        best_model, sample, y_test.loc[sample.index],
        n_repeats=5, random_state=RANDOM_STATE, scoring="roc_auc", n_jobs=-1,
    )
    importance = sorted(
        [{"feature": f, "importance": round(float(m), 5)}
         for f, m in zip(FEATURES, perm.importances_mean)],
        key=lambda d: -d["importance"],
    )

    (ARTIFACT_DIR / "metrics.json").write_text(json.dumps({
        "data_source": source,
        "n_rows": int(len(df)),
        "default_rate": round(float(y.mean()), 4),
        "features": FEATURES,
        "production_model": best["name"],
        "best_params": {
            "logistic_regression": {k: (v if isinstance(v, str) else round(float(v), 5))
                                    for k, v in lr_search.best_params_.items()},
            "gradient_boosting": gb_search.best_params_,
        },
        "cv_folds": 3,
        "models": results,
        "feature_importance": importance,
    }, indent=2))
    # written last: start.sh retrains when the model is older than its metrics
    joblib.dump(best_model, ARTIFACT_DIR / "model.joblib")
    print(f"[done] artifacts written to {ARTIFACT_DIR}")


if __name__ == "__main__":
    main()
