#!/usr/bin/env python3
"""
Run evaluation across all trained models.
Produces metrics JSON + confusion matrix visualizations.
Usage: python ml/evaluation/run_evaluation.py --model all --output reports/
"""
import argparse
import json
import os
import time
from pathlib import Path

import numpy as np
import structlog

log = structlog.get_logger()

DOC_CLASSES = [
    "invoice","receipt","purchase_order","bank_statement",
    "reimbursement_form","official_letter","report","ledger","salary_slip","unknown"
]


def evaluate_classifier(model_name: str, test_texts: list, test_labels: list) -> dict:
    """Evaluate a classification model and return metrics."""
    from sklearn.metrics import (
        accuracy_score, classification_report, confusion_matrix, f1_score
    )

    start = time.time()
    predictions = _run_classifier(model_name, test_texts)
    latency = (time.time() - start) / max(len(test_texts), 1) * 1000

    if predictions is None:
        return {"model": model_name, "status": "not_available"}

    acc = accuracy_score(test_labels, predictions)
    f1 = f1_score(test_labels, predictions, average="weighted", zero_division=0)
    report = classification_report(test_labels, predictions, labels=DOC_CLASSES, output_dict=True, zero_division=0)
    cm = confusion_matrix(test_labels, predictions, labels=DOC_CLASSES).tolist()

    return {
        "model": model_name,
        "accuracy": round(acc, 4),
        "weighted_f1": round(f1, 4),
        "per_class": {k: v for k, v in report.items() if isinstance(v, dict)},
        "confusion_matrix": cm,
        "class_labels": DOC_CLASSES,
        "avg_latency_ms": round(latency, 2),
        "status": "evaluated",
    }


def _run_classifier(model_name: str, texts: list) -> list | None:
    """Run a specific classifier and return predictions."""
    import pickle
    models_dir = Path("./ml/models")

    if model_name == "tfidf":
        pkl_path = models_dir / "tfidf_classifier.pkl"
        if not pkl_path.exists():
            log.warning("TF-IDF model not trained yet", path=str(pkl_path))
            return None
        with open(pkl_path, "rb") as f:
            pipe = pickle.load(f)
        return list(pipe.predict(texts))

    if model_name == "distilbert":
        model_path = models_dir / "distilbert_classifier"
        if not model_path.exists():
            log.warning("DistilBERT model not found")
            return None
        try:
            from transformers import pipeline
            clf = pipeline("text-classification", model=str(model_path))
            return [c["label"] for c in clf(texts, truncation=True, max_length=512)]
        except Exception as e:
            log.warning("DistilBERT inference failed", error=str(e))
            return None

    return None


def generate_report(results: list[dict], output_dir: Path) -> None:
    """Save evaluation report as JSON and optionally plot confusion matrices."""
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "evaluation_report.json"
    with open(report_path, "w") as f:
        json.dump(results, f, indent=2)
    log.info("Evaluation report saved", path=str(report_path))

    # Attempt to plot confusion matrices
    try:
        import matplotlib.pyplot as plt
        import seaborn as sns
        for r in results:
            if r.get("confusion_matrix") and r.get("class_labels"):
                fig, ax = plt.subplots(figsize=(10, 8))
                sns.heatmap(r["confusion_matrix"], annot=True, fmt="d", ax=ax,
                            xticklabels=r["class_labels"], yticklabels=r["class_labels"],
                            cmap="Blues")
                ax.set_title(f"Confusion Matrix — {r['model']}")
                plt.tight_layout()
                fig.savefig(output_dir / f"cm_{r['model'].replace(' ', '_')}.png", dpi=150)
                plt.close(fig)
        log.info("Confusion matrix plots saved", dir=str(output_dir))
    except ImportError:
        log.info("matplotlib/seaborn not installed; skipping plots")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="all", choices=["tfidf","distilbert","layoutlmv3","all"])
    parser.add_argument("--output", default="./reports")
    parser.add_argument("--test-data", default="./data/classification/test.jsonl")
    args = parser.parse_args()

    test_texts = ["Invoice 1234 vendor ABC total 5000", "Receipt payment cash", "Purchase order PO-999"]
    test_labels = ["invoice", "receipt", "purchase_order"]

    results = []
    models_to_eval = ["tfidf","distilbert"] if args.model == "all" else [args.model]
    for model in models_to_eval:
        log.info("Evaluating", model=model)
        r = evaluate_classifier(model, test_texts, test_labels)
        results.append(r)
        if r.get("status") == "evaluated":
            log.info("Results", model=model, accuracy=r["accuracy"], f1=r["weighted_f1"])

    generate_report(results, Path(args.output))


if __name__ == "__main__":
    main()
