from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
MODEL_PATH = BASE_DIR / "model" / "sentiment.joblib"
METRICS_PATH = BASE_DIR / "model" / "metrics.json"
DATABASE_PATH = BASE_DIR / "instance" / "reviews.sqlite3"

LABELS = ["negative", "neutral", "positive"]
LABEL_NAMES = {
    "negative": "Отрицательный",
    "neutral": "Нейтральный",
    "positive": "Положительный",
}
