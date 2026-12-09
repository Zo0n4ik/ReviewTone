"""Подготовка компактной учебной выборки из RuReviews. Сайт этот скрипт не вызывает."""
import csv
import gzip
import hashlib
import json
import random
from collections import Counter
from urllib.request import urlopen

from config import BASE_DIR, LABELS
from text_processing import clean_text

SOURCE_URL = "https://raw.githubusercontent.com/sismetanin/rureviews/master/women-clothing-accessories.3-class.balanced.csv"


def prepare():
    source_dir = BASE_DIR / "data" / "source"
    source_dir.mkdir(parents=True, exist_ok=True)
    source_path = source_dir / "rureviews.csv"
    if not source_path.exists():
        with urlopen(SOURCE_URL, timeout=120) as response:
            source_path.write_bytes(response.read())
    # Удаляем одинаковые тексты после очистки ДО разделения train/test.
    unique = {}
    conflicts = set()
    with source_path.open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file, delimiter="\t"):
            text = row["review"].strip()
            cleaned = clean_text(text)
            label = row["sentiment"]
            # В исходном RuReviews нейтральный класс записан с опечаткой.
            if label == "neautral":
                label = "neutral"
            if len(cleaned) < 10 or label not in LABELS:
                continue
            if cleaned in unique and unique[cleaned]["sentiment"] != label:
                conflicts.add(cleaned)
            unique[cleaned] = {"text": text, "sentiment": label}
    # Фиксируем старые 1800 test и исключаем их из нового обучения.
    with (BASE_DIR / "data" / "baseline_test_predictions.csv").open(encoding="utf-8") as file:
        legacy_test = {row["text"] for row in csv.DictReader(file)}
    with (BASE_DIR / "data" / "original_sample.csv").open(encoding="utf-8") as file:
        original_texts = {clean_text(row["text"]) for row in csv.DictReader(file)}
    generator = random.Random(42)
    selected = []
    for label in LABELS:
        candidates = []
        for cleaned, row in unique.items():
            if cleaned not in conflicts and row["sentiment"] == label:
                candidates.append(row)
        extra_candidates = []
        for row in candidates:
            cleaned = clean_text(row["text"])
            row["split"] = "test" if cleaned in legacy_test else "train"
            if cleaned not in original_texts:
                extra_candidates.append(row)
        generator.shuffle(extra_candidates)
        for row in extra_candidates[:3000]:
            row["split"] = "test"
        for row in extra_candidates[3000:5000]:
            row["split"] = "validation"
        selected.extend(candidates)
    generator.shuffle(selected)
    output = BASE_DIR / "data" / "reviews.csv"
    with output.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=["text", "sentiment", "split"])
        writer.writeheader()
        writer.writerows(selected)
    # В репозитории храним сжатую копию, локально оставляем обычный CSV.
    compressed = gzip.compress(output.read_bytes(), compresslevel=6, mtime=0)
    (BASE_DIR / "data" / "reviews.csv.gz").write_bytes(compressed)
    metadata = {
        "source": SOURCE_URL,
        "authors": "Sergey Smetanin, Michail Komarov (2019)",
        "source_sha256": hashlib.sha256(source_path.read_bytes()).hexdigest(),
        "subset_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
        "license": "Apache-2.0; see LICENSE-RuReviews.txt",
        "random_state": 42,
        "rows": len(selected),
        "classes": dict(Counter(row["sentiment"] for row in selected)),
        "splits": dict(Counter(row["split"] for row in selected)),
        "conflicting_cleaned_texts_removed": len(conflicts),
    }
    (BASE_DIR / "data" / "metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("Выборка сохранена:", len(selected), "отзывов")


if __name__ == "__main__":
    prepare()
