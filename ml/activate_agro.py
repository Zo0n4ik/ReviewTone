import json, csv, gzip
from pathlib import Path

root = Path(__file__).resolve().parents[1]
r = json.loads((root / "ml/reports/agro/evaluation.json").read_text(encoding="utf-8"))
m = r["comparison"][r["selected"]]
current = dict(
    version=r["version"],
    dataset_sha256=r["dataset_sha256"],
    model_sha256=r["model_sha256"],
    active=r["selected"],
    models={
        k: dict(
            v,
            validation_f1=r["experiments"]
            .get(k, {})
            .get("validation", {})
            .get("macro_f1", 0),
        )
        for k, v in r["comparison"].items()
    },
    counts=dict(
        train=sum(r["counts"]["train"].values()),
        validation_selection=sum(r["counts"]["validation"].values()),
        validation_calibration=0,
        test=r["test_n"],
    ),
    label_order=["negative", "neutral", "positive"],
    seed=42,
    benchmarks_seconds=r["benchmark_seconds"],
    environment=dict(platform="macOS ARM64, Python 3.13"),
    domain="food",
    probability_note="native, uncalibrated",
)
(root / "ml/reports/agro/current.json").write_text(
    json.dumps(current, ensure_ascii=False, indent=2)
)
rows = json.load(gzip.open(root / "data/agro/food_reviews.json.gz", "rt", encoding="utf-8"))
demo = rows[:60]
fields = [
    "text",
    "product_id",
    "product_name",
    "category",
    "review_date",
    "rating",
    "source",
]
with (root / "data/demo/reviews_agro.csv").open(
    "w", encoding="utf-8-sig", newline=""
) as f:
    w = csv.writer(f)
    w.writerow(fields)
    for r in demo:
        w.writerow(
            [
                r["text"],
                r["product_id"],
                "Пищевая продукция WB #" + r["product_id"],
                "Продукты питания",
                r["date"],
                r["rating"],
                "WB research · реальные отзывы · CC-BY-NC-SA",
            ]
        )
print("activated", current["version"], m["accuracy"], m["macro_f1"])
