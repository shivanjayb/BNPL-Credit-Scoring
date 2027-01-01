"""Scoring service: phone + amount -> stored, explained decision.

Shared by the API and the demo-data seeder so both go through the same model,
policy and storage path.
"""

from __future__ import annotations

import json
import statistics
import warnings
from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
from threadpoolctl import ThreadpoolController

from .decision import decide, probability_to_score
from .features import (
    MODEL_FEATURES,
    build_customer_profile,
    contextual_features,
    to_model_vector,
)
from .store import Store

ARTIFACT_DIR = Path(__file__).resolve().parents[2] / "ml" / "artifacts"

# Inputs are plain arrays on purpose (building a DataFrame per request is slow);
# Scorer checks the column order once at startup instead.
warnings.filterwarnings("ignore", message="X does not have valid feature names")

# Model inputs a person would recognise, as (profile field, label).
FACTORS = [
    ("missed_payments", "Missed payments"),
    ("credit_utilization", "Credit utilization"),
    ("monthly_income", "Monthly income"),
    ("open_credit_lines", "Open credit lines"),
    ("dependents", "Dependents"),
    ("age", "Age"),
]
TYPICAL_AMOUNT_TO_INCOME = 0.05


def typical_profile(n: int = 1000) -> dict:
    """Median customer, the reference point for score explanations."""
    sample = [build_customer_profile(f"typical-{i}") for i in range(n)]
    return {field: statistics.median_low(p[field] for p in sample)
            for field, _ in FACTORS}


class Scorer:
    def __init__(self, artifact_dir: Path = ARTIFACT_DIR) -> None:
        model_path = artifact_dir / "model.joblib"
        if not model_path.exists():
            raise RuntimeError("Model artifact missing - run: python ml/train.py")
        self.model = joblib.load(model_path)
        self.model_metrics = json.loads((artifact_dir / "metrics.json").read_text())
        if self.model_metrics["features"] != MODEL_FEATURES:
            raise RuntimeError("Model was trained on different features than the API "
                               "builds - rerun: python ml/train.py")
        # both models train with balanced class weights, which inflates predicted
        # default probabilities by the reweighting factor; undo it at serve time
        dr = self.model_metrics["default_rate"]
        self.imbalance_ratio = (1 - dr) / dr
        self.typical = typical_profile()
        # Must follow joblib.load, which is what loads the OpenMP library.
        self.openmp = ThreadpoolController().select(user_api="openmp")
        # warm up: first sklearn predict allocates lazily and would spike p99
        self.predict([[0.0] * len(self.model_metrics["features"])])

    def predict(self, vectors: list[list[float]]) -> np.ndarray:
        # A request is only a few rows. Splitting them across every core costs more
        # than it saves and stalls whenever another process is using a core.
        with self.openmp.limit(limits=1):
            raw = self.model.predict_proba(np.asarray(vectors))[:, 1]
        return raw / (raw + self.imbalance_ratio * (1 - raw))

    def assess(self, profile: dict, ctx: dict) -> tuple[float, list[dict]]:
        """Default probability plus how much each input moved the score.

        Each factor's impact is the score minus the score this customer would
        have if that one input were typical. One batched predict call, so the
        explanation costs about the same as the prediction.
        """
        vectors = [to_model_vector(profile, ctx)]
        for field, _ in FACTORS:
            vectors.append(to_model_vector(
                {**profile, field: self.typical[field]}, ctx))
        vectors.append(to_model_vector(
            profile, {**ctx, "amount_to_income_ratio": TYPICAL_AMOUNT_TO_INCOME}))
        probs = self.predict(vectors)
        scores = [probability_to_score(float(p)) for p in probs]
        factors = [
            {"code": field, "label": label, "value": profile[field],
             "typical": self.typical[field], "impact": scores[0] - s}
            for (field, label), s in zip(FACTORS, scores[1:])
        ]
        factors.append({
            "code": "amount_to_income_ratio", "label": "Purchase size vs income",
            "value": ctx["amount_to_income_ratio"],
            "typical": TYPICAL_AMOUNT_TO_INCOME, "impact": scores[0] - scores[-1]})
        factors.sort(key=lambda f: -abs(f["impact"]))
        return float(probs[0]), factors

    def score(self, store: Store, profile: dict, phone_last4: str, amount: float,
              now: datetime) -> dict:
        ctx = contextual_features(amount, profile, now)
        p_default, factors = self.assess(profile, ctx)
        outstanding, has_overdue = store.exposure(profile["phone_hash"], now.date())
        result = decide(p_default, amount, profile, ctx, factors=factors,
                        outstanding=outstanding, has_overdue=has_overdue,
                        today=now.date())
        return {
            **result, "default_probability": round(p_default, 4),
            "purchase_amount": amount, "factors": factors, "profile": profile,
            "phone_last4": phone_last4,
        }
