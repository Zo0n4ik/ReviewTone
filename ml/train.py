"""Train only on train; select on validation-selection; calibrate on validation-calibration."""

import csv, gzip, hashlib, io, json, platform, re, sys, time, unicodedata
from collections import Counter
from pathlib import Path
import joblib, sklearn, psutil
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.model_selection import train_test_split
from sklearn.linear_model import LogisticRegression
from sklearn.svm import LinearSVC
from sklearn.naive_bayes import MultinomialNB
from sklearn.calibration import CalibratedClassifierCV
from sklearn.frozen import FrozenEstimator
from sklearn.metrics import (
    classification_report,
    confusion_matrix,
    accuracy_score,
    f1_score,
    log_loss,
)


def main(path):
    raw = Path(path).read_bytes()
    if path.endswith(".gz"):
        raw = gzip.decompress(raw)
    groups = {}
    rejected = 0
    raw_counts = Counter()
    for r in csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), delimiter="\t"):
        label = {"neautral": "neutral"}.get(r["sentiment"], r["sentiment"])
        raw_counts[label] += 1
        if label not in ("negative", "neutral", "positive"):
            raise ValueError("Unexpected label")
        key = re.sub(
            r"\s+", " ", unicodedata.normalize("NFKC", r["review"]).casefold()
        ).strip()
        if not 3 <= len(r["review"]) <= 3000 or not re.search("[а-яё]", key):
            rejected += 1
            continue
        groups.setdefault(key, []).append((r["review"], label))
    rows = [
        (k, v[0][0], v[0][1]) for k, v in groups.items() if len({x[1] for x in v}) == 1
    ]
    texts = [r[1] for r in rows]
    labels = [r[2] for r in rows]
    order = ["negative", "neutral", "positive"]
    assert set(labels) == set(order)
    train, hold = train_test_split(
        list(range(len(rows))), test_size=0.25, stratify=labels, random_state=42
    )
    val, test = train_test_split(
        hold, test_size=0.6, stratify=[labels[i] for i in hold], random_state=42
    )
    select, cal = train_test_split(
        val, test_size=0.5, stratify=[labels[i] for i in val], random_state=42
    )
    assert not (set(train) & set(test) or set(val) & set(test) or set(train) & set(val))
    features = FeatureUnion(
        [
            (
                "word",
                TfidfVectorizer(
                    ngram_range=(1, 2), min_df=3, max_features=60000, sublinear_tf=True
                ),
            ),
            (
                "char",
                TfidfVectorizer(
                    analyzer="char",
                    ngram_range=(3, 5),
                    min_df=3,
                    max_features=80000,
                    sublinear_tf=True,
                ),
            ),
        ]
    )
    print("Vectorizing", len(rows), Counter(labels), flush=True)
    start = time.perf_counter()
    X = features.fit_transform([texts[i] for i in train])
    V = features.transform([texts[i] for i in select])
    C = features.transform([texts[i] for i in cal])
    T = features.transform([texts[i] for i in test])
    feature_seconds = time.perf_counter() - start
    models = {}
    reports = {}
    for name, m in [
        ("logistic", LogisticRegression(C=4, max_iter=400)),
        ("svm", LinearSVC(C=1)),
        ("naive_bayes", MultinomialNB(alpha=0.5)),
    ]:
        start = time.perf_counter()
        m.fit(X, [labels[i] for i in train])
        seconds = time.perf_counter() - start
        reports[name] = {
            "train_seconds": seconds,
            "validation_f1": f1_score(
                [labels[i] for i in select], m.predict(V), average="macro"
            ),
        }
        models[name] = m
        print(name, reports[name], flush=True)
    chosen = max(reports, key=lambda n: reports[n]["validation_f1"])
    calibrated = CalibratedClassifierCV(
        FrozenEstimator(models[chosen]), method="sigmoid"
    )
    calibrated.fit(C, [labels[i] for i in cal])
    models["calibrated"] = calibrated
    reports["calibrated"] = {"base": chosen, "calibration_n": len(cal)}
    truth = [labels[i] for i in test]
    for name, m in models.items():
        pred = m.predict(T)
        reports[name].update(
            accuracy=accuracy_score(truth, pred),
            macro_f1=f1_score(truth, pred, average="macro"),
            class_metrics=classification_report(truth, pred, output_dict=True),
            matrix=confusion_matrix(truth, pred, labels=order).tolist(),
        )
        if hasattr(m, "predict_proba"):
            reports[name]["log_loss"] = log_loss(
                truth, m.predict_proba(T), labels=order
            )
    out = Path("ml/artifacts")
    out.mkdir(parents=True, exist_ok=True)
    pipe = Pipeline([("features", features), ("classifier", calibrated)])
    joblib.dump(pipe, out / "model.joblib", compress=3)
    benchmarks = {}
    for n in [1, 100, 1000]:
        start = time.perf_counter()
        pipe.predict_proba([texts[i] for i in test[:n]])
        benchmarks[str(n)] = time.perf_counter() - start
    sha = hashlib.sha256(raw).hexdigest()
    version = hashlib.sha256(
        (sha + "seed42-3class-calibrated-v2").encode()
    ).hexdigest()[:12]
    report = {
        "version": version,
        "created_at": __import__("datetime")
        .datetime.now(__import__("datetime").timezone.utc)
        .isoformat(),
        "dataset_sha256": sha,
        "model_sha256": hashlib.sha256((out / "model.joblib").read_bytes()).hexdigest(),
        "seed": 42,
        "counts": {
            "raw": sum(raw_counts.values()),
            "invalid": rejected,
            "deduplicated": len(rows),
            "conflicting_groups": sum(
                len({x[1] for x in v}) > 1 for v in groups.values()
            ),
            "train": len(train),
            "validation_selection": len(select),
            "validation_calibration": len(cal),
            "test": len(test),
        },
        "label_order": order,
        "models": reports,
        "active": "calibrated",
        "external_test": False,
        "feature_seconds": feature_seconds,
        "benchmarks_seconds": benchmarks,
        "rss_mb": psutil.Process().memory_info().rss / 1024**2,
        "environment": {
            "python": platform.python_version(),
            "sklearn": sklearn.__version__,
            "platform": platform.platform(),
        },
        "label_mapping": {"neautral": "neutral"},
    }
    dest = Path("ml/reports")
    dest.mkdir(exist_ok=True)
    (dest / "evaluation.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2)
    )
    splits = {
        "train": train,
        "validation_selection": select,
        "validation_calibration": cal,
        "test": test,
    }
    (dest / "split.json").write_text(
        json.dumps(
            {
                k: [hashlib.sha256(rows[i][0].encode()).hexdigest() for i in v]
                for k, v in splits.items()
            }
        )
    )
    pred = calibrated.predict(T)
    with (dest / "test_predictions.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["text_sha256", "true", "predicted"])
        w.writerows(
            (hashlib.sha256(rows[i][0].encode()).hexdigest(), y, p)
            for i, y, p in zip(test, truth, pred)
        )
    errors = [
        {"text": texts[i], "true": y, "predicted": str(p)}
        for i, y, p in zip(test, truth, pred)
        if y != p
    ]
    (dest / "errors.json").write_text(
        json.dumps(errors[:12], ensure_ascii=False, indent=2)
    )
    # Random real review sample reserved for a separate, explicitly agent-annotated ABSA diagnostic.
    (dest / "absa_candidates.json").write_text(
        json.dumps(
            [{"text": texts[i], "label": labels[i]} for i in test[:40]],
            ensure_ascii=False,
            indent=2,
        )
    )
    print(json.dumps(report, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
