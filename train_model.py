"""Запуск: python train_model.py. Обучение не происходит при открытии сайта."""
import csv
import hashlib
import json

import joblib
import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline

from config import BASE_DIR, LABELS, METRICS_PATH, MODEL_PATH
from text_processing import clean_text


def load_dataset(path):
    texts = []
    labels = []
    unique_texts = set()
    with path.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            text = clean_text(row["text"])
            label = row["sentiment"]
            if not text or label not in LABELS:
                raise ValueError("В обучающей выборке есть некорректная строка")
            if text in unique_texts:
                raise ValueError("В выборке есть дубликат после очистки")
            unique_texts.add(text)
            texts.append(text)
            labels.append(label)
    return texts, labels


def train():
    dataset_path = BASE_DIR / "data" / "reviews.csv"
    texts, labels = load_dataset(dataset_path)
    # Сначала разделяем данные. Словарь TF-IDF строится только по train.
    train_texts, test_texts, train_labels, test_labels = train_test_split(
        texts, labels, test_size=0.2, random_state=42, stratify=labels
    )
    model = Pipeline([
        ("tfidf", TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)),
        ("classifier", LogisticRegression(max_iter=1000, random_state=42)),
    ])
    model.fit(train_texts, train_labels)
    predictions = model.predict(test_texts)
    report = classification_report(test_labels, predictions, labels=LABELS, output_dict=True)
    dataset_hash = hashlib.sha256(dataset_path.read_bytes()).hexdigest()
    metrics = {
        "version": dataset_hash[:12],
        "dataset_sha256": dataset_hash,
        "sklearn_version": sklearn.__version__,
        "random_state": 42,
        "train_size": len(train_texts),
        "test_size": len(test_texts),
        "accuracy": accuracy_score(test_labels, predictions),
        "macro_f1": f1_score(test_labels, predictions, average="macro"),
        "labels": LABELS,
        "confusion_matrix": confusion_matrix(test_labels, predictions, labels=LABELS).tolist(),
        "report": report,
    }
    MODEL_PATH.parent.mkdir(exist_ok=True)
    joblib.dump({"pipeline": model, "version": metrics["version"]}, MODEL_PATH)
    METRICS_PATH.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    # Сохраняем ВСЕ прогнозы проверки, чтобы ошибки можно было изучить.
    with (BASE_DIR / "data" / "test_predictions.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["text", "expected", "predicted"])
        writer.writerows(zip(test_texts, test_labels, predictions))
    print(classification_report(test_labels, predictions, labels=LABELS))
    print("Модель сохранена:", MODEL_PATH)


if __name__ == "__main__":
    train()
