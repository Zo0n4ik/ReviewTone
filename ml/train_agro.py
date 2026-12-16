"""Food-domain experiment with product/text connected groups and a locked holdout."""

import csv, gzip, hashlib, io, json, re, sys, time, unicodedata
from collections import Counter
from pathlib import Path
import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.linear_model import LogisticRegression
from sklearn.svm import LinearSVC
from sklearn.naive_bayes import MultinomialNB, ComplementNB
from sklearn.calibration import CalibratedClassifierCV
from sklearn.frozen import FrozenEstimator
from sklearn.metrics import (
    accuracy_score,
    f1_score,
    classification_report,
    confusion_matrix,
)

ROOT = Path(__file__).resolve().parents[1]
LABELS = ["negative", "neutral", "positive"]


def metrics(y, p):
    return dict(
        accuracy=accuracy_score(y, p),
        macro_f1=f1_score(y, p, average="macro", labels=LABELS, zero_division=0),
        weighted_f1=f1_score(y, p, average="weighted", zero_division=0),
        class_metrics=classification_report(
            y, p, labels=LABELS, output_dict=True, zero_division=0
        ),
        matrix=confusion_matrix(y, p, labels=LABELS).tolist(),
    )


def main(path):
    raw = Path(path).read_bytes()
    records = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    rows = []
    seen = {}
    conflicts = set()
    norm = lambda x: re.sub(
        r"\s+", " ", unicodedata.normalize("NFKC", x).casefold()
    ).strip()
    for r in records:
        if r["category"] != "food":
            continue
        text = "\n".join(r[k].strip() for k in ["text", "pros", "cons"] if r[k].strip())
        key = norm(text)
        label = (
            "negative"
            if int(r["rating"]) <= 2
            else "neutral"
            if r["rating"] == "3"
            else "positive"
        )
        if not 3 <= len(text) <= 3000:
            continue
        if key in seen:
            if seen[key]["label"] != label:
                conflicts.add(key)
            continue
        row = dict(
            text=text,
            key=key,
            label=label,
            product_id=r["product_id"],
            review_id=r["review_id"],
            date=r["date"][:10],
            rating=int(r["rating"]),
        )
        seen[key] = row
    rows = [r for k, r in seen.items() if k not in conflicts]
    texts = [r["text"] for r in rows]
    y = [r["label"] for r in rows]
    groups = [r["product_id"] for r in rows]
    # Fixed group stratification, not a search over test performance.
    trainval, test = next(
        StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42).split(
            texts, y, groups
        )
    )
    ti, vi = next(
        StratifiedGroupKFold(n_splits=4, shuffle=True, random_state=43).split(
            trainval, [y[i] for i in trainval], [groups[i] for i in trainval]
        )
    )
    train = [int(trainval[i]) for i in ti]
    val = [int(trainval[i]) for i in vi]
    test = list(map(int, test))
    for a, b in [(train, val), (train, test), (val, test)]:
        assert not {groups[i] for i in a} & {groups[i] for i in b}
    assert all(set(y[i] for i in v) == set(LABELS) for v in [train, val, test])
    out = ROOT / "ml/reports/agro"
    out.mkdir(parents=True, exist_ok=True)
    split = {"train": train, "validation": val, "test": test}
    (out / "split.json").write_text(
        json.dumps(
            {k: [rows[i]["review_id"] for i in v] for k, v in split.items()}, indent=2
        )
    )
    data = ROOT / "data/agro"
    data.mkdir(exist_ok=True)
    with gzip.open(data / "food_reviews.json.gz", "wt", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False)
    print(
        "split",
        {k: dict(Counter(y[i] for i in v)) for k, v in split.items()},
        flush=True,
    )
    features = FeatureUnion(
        [
            (
                "word",
                TfidfVectorizer(
                    ngram_range=(1, 2), min_df=2, max_features=60000, sublinear_tf=True
                ),
            ),
            (
                "char",
                TfidfVectorizer(
                    analyzer="char",
                    ngram_range=(3, 5),
                    min_df=2,
                    max_features=80000,
                    sublinear_tf=True,
                ),
            ),
        ]
    )
    X = features.fit_transform([texts[i] for i in train])
    V = features.transform([texts[i] for i in val])
    T = features.transform([texts[i] for i in test])
    models = {}
    experiments = {}
    for name, m in (
        [
            (
                f"LR_C{c}_" + str(weight),
                LogisticRegression(C=c, class_weight=weight, max_iter=500),
            )
            for c in [1, 4, 12]
            for weight in [None, "balanced"]
        ]
        + [(f"SVM_C{c}", LinearSVC(C=c, class_weight="balanced")) for c in [0.5, 2]]
        + [("NB", MultinomialNB(alpha=0.5)), ("ComplementNB", ComplementNB(alpha=0.5))]
    ):
        start = time.perf_counter()
        m.fit(X, [y[i] for i in train])
        experiments[name] = dict(
            validation=metrics([y[i] for i in val], m.predict(V)),
            train_seconds=time.perf_counter() - start,
        )
        models[name] = m
        print(name, experiments[name]["validation"]["macro_f1"], flush=True)
    chosen = max(experiments, key=lambda k: experiments[k]["validation"]["macro_f1"])
    active = CalibratedClassifierCV(FrozenEstimator(models[chosen]), method="sigmoid")
    active.fit(V, [y[i] for i in val])
    # Calibration shares selection validation and is disclosed; no hyperparameter uses test.
    test_y = [y[i] for i in test]
    comparison = {}
    baseline = joblib.load(ROOT / "ml/baseline/model.joblib")
    comparison["old_clothing"] = metrics(
        test_y, baseline.predict([texts[i] for i in test])
    )
    for name, m in models.items():
        comparison[name] = metrics(test_y, m.predict(T))
    comparison["calibrated_diagnostic"] = metrics(test_y, active.predict(T))
    pipe = Pipeline([("features", features), ("classifier", models[chosen])])
    dest = ROOT / "ml/artifacts/agro.joblib"
    joblib.dump(pipe, dest, compress=3)
    benchmark = {}
    for n in [1, 100, 1000]:
        batch = [texts[test[i % len(test)]] for i in range(n)]
        start = time.perf_counter()
        pipe.predict_proba(batch)
        benchmark[str(n)] = time.perf_counter() - start
    report = dict(
        dataset_sha256=hashlib.sha256(raw).hexdigest(),
        version=hashlib.sha256(dest.read_bytes()).hexdigest()[:12],
        model_sha256=hashlib.sha256(dest.read_bytes()).hexdigest(),
        model_bytes=dest.stat().st_size,
        selected=chosen,
        active_probability_note="Native probabilities are not calibrated; calibrated model is diagnostic only and never selected from test",
        counts={k: dict(Counter(y[i] for i in v)) for k, v in split.items()},
        n=len(rows),
        product_groups=len(set(groups)),
        test_n=len(test),
        experiments=experiments,
        comparison=comparison,
        benchmark_seconds=benchmark,
        seed=42,
        split_protocol="StratifiedGroupKFold 5 outer, 4 inner, group product_id; exact normalized text deduplicated; validation reused for selection and calibration, calibration not independently assessed",
        external_test=False,
        license="CC-BY-NC-SA-4.0, educational noncommercial only",
    )
    (out / "evaluation.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2)
    )
    pred = models[chosen].predict(T)
    (out / "errors.json").write_text(
        json.dumps(
            [dict(rows[i], predicted=str(p)) for i, p in zip(test, pred) if p != y[i]][
                :30
            ],
            ensure_ascii=False,
            indent=2,
        )
    )
    import runpy

    runpy.run_path(str(ROOT / "ml/activate_agro.py"))
    print("RESULT", chosen, comparison[chosen], flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
