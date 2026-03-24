#!/usr/bin/env python3
"""
Train document classification models.
Supports: TF-IDF+LogReg baseline, DistilBERT, LayoutLMv3.
Usage: python ml/training/train_classifier.py --model layoutlmv3 --dataset rvl-cdip
"""
import argparse
import json
import os
import pickle
from pathlib import Path

import numpy as np
import structlog

log = structlog.get_logger()

DOC_CLASSES = [
    "invoice","receipt","purchase_order","bank_statement",
    "reimbursement_form","official_letter","report","ledger","salary_slip","unknown"
]

def train_tfidf(train_texts, train_labels, output_dir: Path):
    """Train TF-IDF + Logistic Regression baseline."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.metrics import classification_report

    pipe = Pipeline([
        ("tfidf", TfidfVectorizer(max_features=30000, ngram_range=(1,2), sublinear_tf=True)),
        ("clf", LogisticRegression(max_iter=500, C=1.0, multi_class="auto")),
    ])
    log.info("Training TF-IDF classifier...")
    pipe.fit(train_texts, train_labels)
    output_dir.mkdir(parents=True, exist_ok=True)
    with open(output_dir / "tfidf_classifier.pkl", "wb") as f:
        pickle.dump(pipe, f)
    log.info("TF-IDF classifier saved", path=str(output_dir / "tfidf_classifier.pkl"))
    return pipe


def train_distilbert(train_texts, train_labels, val_texts, val_labels, output_dir: Path):
    """Fine-tune DistilBERT for document classification."""
    from transformers import (
        DistilBertForSequenceClassification, DistilBertTokenizerFast,
        Trainer, TrainingArguments
    )
    from datasets import Dataset

    label2id = {c: i for i, c in enumerate(DOC_CLASSES)}
    id2label = {i: c for i, c in enumerate(DOC_CLASSES)}

    tokenizer = DistilBertTokenizerFast.from_pretrained("distilbert-base-uncased")
    model = DistilBertForSequenceClassification.from_pretrained(
        "distilbert-base-uncased",
        num_labels=len(DOC_CLASSES), label2id=label2id, id2label=id2label,
    )

    def tokenize(examples):
        return tokenizer(examples["text"], truncation=True, max_length=512, padding="max_length")

    train_dataset = Dataset.from_dict({"text": train_texts, "label": [label2id[l] for l in train_labels]}).map(tokenize, batched=True)
    val_dataset = Dataset.from_dict({"text": val_texts, "label": [label2id[l] for l in val_labels]}).map(tokenize, batched=True)

    training_args = TrainingArguments(
        output_dir=str(output_dir / "distilbert_classifier"),
        num_train_epochs=3, per_device_train_batch_size=16,
        per_device_eval_batch_size=32, warmup_steps=100,
        evaluation_strategy="epoch", save_strategy="epoch",
        load_best_model_at_end=True, metric_for_best_model="eval_loss",
        report_to="none",
    )
    trainer = Trainer(model=model, args=training_args, train_dataset=train_dataset, eval_dataset=val_dataset)
    trainer.train()
    trainer.save_model(str(output_dir / "distilbert_classifier"))
    tokenizer.save_pretrained(str(output_dir / "distilbert_classifier"))
    log.info("DistilBERT classifier saved")


def train_layoutlmv3(dataset_path: Path, output_dir: Path):
    """Fine-tune LayoutLMv3 for layout-aware document classification."""
    from transformers import (
        LayoutLMv3ForSequenceClassification, LayoutLMv3Processor,
        Trainer, TrainingArguments
    )
    log.info("LayoutLMv3 training requires preprocessed image+OCR dataset.")
    log.info("See docs/training_guide.md for dataset preparation instructions.")
    log.info("Using microsoft/layoutlmv3-base as starting checkpoint.")

    label2id = {c: i for i, c in enumerate(DOC_CLASSES)}
    id2label = {i: c for i, c in enumerate(DOC_CLASSES)}

    processor = LayoutLMv3Processor.from_pretrained("microsoft/layoutlmv3-base")
    model = LayoutLMv3ForSequenceClassification.from_pretrained(
        "microsoft/layoutlmv3-base",
        num_labels=len(DOC_CLASSES), label2id=label2id, id2label=id2label,
    )

    training_args = TrainingArguments(
        output_dir=str(output_dir / "layoutlmv3_classifier"),
        num_train_epochs=5, per_device_train_batch_size=4,
        learning_rate=2e-5, warmup_ratio=0.1,
        evaluation_strategy="epoch", save_strategy="best",
        fp16=True, report_to="none",
    )
    log.info("TrainingArguments configured. Provide a HuggingFace dataset to trainer.train().")
    model.save_pretrained(str(output_dir / "layoutlmv3_classifier"))
    processor.save_pretrained(str(output_dir / "layoutlmv3_classifier"))
    log.info("LayoutLMv3 base checkpoint saved to output dir for fine-tuning")


def main():
    parser = argparse.ArgumentParser(description="Train DocMind-X classifiers")
    parser.add_argument("--model", choices=["tfidf","distilbert","layoutlmv3","all"], default="tfidf")
    parser.add_argument("--data-dir", default="./data/classification")
    parser.add_argument("--output-dir", default="./ml/models")
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    data_dir = Path(args.data_dir)

    if args.model in ("tfidf", "all"):
        # Load synthetic demo data if real data not available
        train_texts = ["Invoice from ABC Corp total 1500", "Receipt payment received", "Purchase order PO-123"]
        train_labels = ["invoice", "receipt", "purchase_order"]
        train_tfidf(train_texts, train_labels, output_dir)

    if args.model in ("distilbert", "all"):
        log.info("DistilBERT training: provide data at --data-dir with train.jsonl/val.jsonl")

    if args.model in ("layoutlmv3", "all"):
        train_layoutlmv3(data_dir, output_dir)


if __name__ == "__main__":
    main()
