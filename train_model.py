"""Обучение выбранной на validation конфигурации. Сравнение в experiments.py."""
import csv
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path

from scipy.special import softmax
from sklearn.metrics import log_loss
import joblib
import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score
from sklearn.pipeline import FeatureUnion, Pipeline

from config import BASE_DIR, LABELS, METRICS_PATH, MODEL_PATH
from text_processing import clean_text, mark_negation

DATA_DIR = BASE_DIR / "data"


def read_rows(path):
    if path.exists():
        file = path.open(encoding="utf-8", newline="")
    else:
        file = gzip.open(str(path) + ".gz", "rt", encoding="utf-8", newline="")
    with file:
        return list(csv.DictReader(file))


def load_dataset(path):
    texts = []
    labels = []
    unique = set()
    for row in read_rows(path):
        text = clean_text(row["text"])
        if not text or row["sentiment"] not in LABELS or text in unique:
            raise ValueError("Пустой текст, неизвестная метка или дубликат в выборке")
        unique.add(text)
        texts.append(text)
        labels.append(row["sentiment"])
    return texts, labels


def get_split(rows, split):
    texts = []
    labels = []
    for row in rows:
        if row["split"] == split:
            texts.append(clean_text(row["text"]))
            labels.append(row["sentiment"])
    return texts, labels


def prepare_colloquial(excluded_texts):
    templates = json.loads((DATA_DIR / "colloquial_templates.json").read_text(encoding="utf-8"))
    rows = []
    seen = set(excluded_texts)
    for label in LABELS:
        for item in templates["items"]:
            for phrase in templates[label]:
                text = clean_text(item + ": " + phrase)
                if text not in seen:
                    rows.append({"text": text, "sentiment": label})
                    seen.add(text)
    with (DATA_DIR / "colloquial_train.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=["text", "sentiment"])
        writer.writeheader()
        writer.writerows(rows)
    return rows


def create_model(use_characters):
    words = TfidfVectorizer(ngram_range=(1, 2), min_df=2,
                            max_features=120000, sublinear_tf=True,
                            preprocessor=mark_negation)
    features = words
    if use_characters:
        # Части слов помогают распознавать окончания и небольшие опечатки.
        characters = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5),
                                    min_df=3, max_features=80000, sublinear_tf=True)
        features = FeatureUnion(
            [("words", words), ("characters", characters)],
            transformer_weights={"words": 1.0, "characters": 0.5},
        )
    return Pipeline([
        ("tfidf", features),
        ("classifier", LogisticRegression(C=0.5, solver="saga", tol=0.001, max_iter=500, random_state=42)),
    ])


def measure(model, texts, labels):
    predictions = model.predict(texts)
    return {
        "size": len(labels),
        "accuracy": accuracy_score(labels, predictions),
        "macro_f1": f1_score(labels, predictions, average="macro", zero_division=0),
        "labels": LABELS,
        "confusion_matrix": confusion_matrix(labels, predictions, labels=LABELS).tolist(),
        "report": classification_report(labels, predictions, labels=LABELS, output_dict=True, zero_division=0),
    }


def save_predictions(model, texts, labels, name):
    predictions = model.predict(texts)
    with (DATA_DIR / name).open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["text", "expected", "predicted"])
        writer.writerows(zip(texts, labels, predictions))


def train():
    dataset_path = DATA_DIR / "reviews.csv"
    load_dataset(dataset_path)  # Проверка меток и отсутствия повторов.
    rows = read_rows(dataset_path)
    if {r["split"] for r in rows} != {"train", "validation", "test"}:
        raise ValueError("Проверьте разделение данных")
    train_texts, train_labels = get_split(rows, "train")
    validation_texts, validation_labels = get_split(rows, "validation")
    test_texts, test_labels = get_split(rows, "test")
    excluded = set(clean_text(row["text"]) for row in rows)
    for name in ["challenge.csv", "user_examples.csv", "acceptance.csv"]:
        excluded.update(clean_text(row["text"]) for row in read_rows(DATA_DIR / name))
    colloquial = prepare_colloquial(excluded)
    real_train_size = len(train_texts)
    for row in colloquial:
        train_texts.append(row["text"])
        train_labels.append(row["sentiment"])
    # Повышаем вес редких разговорных формулировок.
    weights = [1.0] * real_train_size + [3.0] * len(colloquial)
    best_model = create_model(True)
    # При равной частоте на границе max_features разные версии NumPy
    # могут выбирать разные слова. Фиксируем словари исходного train.
    if dataset_path.exists():
        dataset_bytes = dataset_path.read_bytes()
    else:
        dataset_bytes = gzip.decompress((DATA_DIR / "reviews.csv.gz").read_bytes())
    dataset_hash = hashlib.sha256(dataset_bytes).hexdigest()
    if dataset_hash == "41e518b9f2e8878059fe2b639c8f7ffdd319f474ec9c6edc01df0ad956033c7a":
        with gzip.open(DATA_DIR / "vocabulary.json.gz", "rt", encoding="utf-8") as file:
            vocab = json.load(file)
        for key, vectorizer in best_model[0].transformer_list:
            vectorizer.set_params(vocabulary=vocab[key])
    best_model.fit(train_texts, train_labels, classifier__sample_weight=weights)
    # Температура влияет на уверенность, но сохраняет порядок классов.
    logits = best_model.decision_function(validation_texts)
    losses = {str(t): float(log_loss(validation_labels, softmax(logits / t, axis=1)))
              for t in (0.7, 0.8, 0.9, 1.0, 1.1, 1.2)}
    temperature = float(min(losses, key=losses.get))
    best_model[-1].coef_ /= temperature
    best_model[-1].intercept_ /= temperature
    validation = measure(best_model, validation_texts, validation_labels)
    best_name = "words_and_characters"
    comparisons = [{"name": best_name, "validation": validation}]
    # Test открываем только после выбора варианта по validation.
    metrics = measure(best_model, test_texts, test_labels)
    recipe = dataset_hash + json.dumps(comparisons, sort_keys=True)
    recipe += (DATA_DIR / "colloquial_templates.json").read_text(encoding="utf-8")
    recipe += (BASE_DIR / "text_processing.py").read_text(encoding="utf-8")
    recipe += Path(__file__).read_text(encoding="utf-8")
    version = hashlib.sha256(recipe.encode("utf-8")).hexdigest()[:12]
    metrics.update({
        "version": version,
        "dataset_sha256": dataset_hash,
        "sklearn_version": sklearn.__version__,
        "temperature": temperature,
        "validation_log_loss": losses,
        "random_state": 42,
        "model_type": best_name,
        "train_size": len(train_texts),
        "real_train_size": real_train_size,
        "synthetic_train_size": len(colloquial),
        "validation_size": len(validation_texts),
        "test_size": len(test_texts),
        "comparisons": comparisons,
        "real_train_classes": dict(Counter(train_labels[:real_train_size])),
    })
    MODEL_PATH.parent.mkdir(exist_ok=True)
    joblib.dump({"pipeline": best_model, "version": version}, MODEL_PATH, compress=3)
    MODEL_PATH.with_suffix(".sha256").write_text(hashlib.sha256(MODEL_PATH.read_bytes()).hexdigest())
    save_predictions(best_model, test_texts, test_labels, "test_predictions.csv")
    for name in ["challenge", "user_examples"]:
        checks = read_rows(DATA_DIR / (name + ".csv"))
        texts = [clean_text(row["text"]) for row in checks]
        labels = [row["sentiment"] for row in checks]
        metrics[name] = measure(best_model, texts, labels)
        save_predictions(best_model, texts, labels, name + "_predictions.csv")
    METRICS_PATH.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Выбран:", best_name, "Test accuracy:", metrics["accuracy"], flush=True)
    print("Разговорные проверки:", metrics["challenge"]["accuracy"], flush=True)
    print("Фразы пользователя:", metrics["user_examples"]["accuracy"], flush=True)


if __name__ == "__main__":
    train()
