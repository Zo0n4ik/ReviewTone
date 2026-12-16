"""Diagnostic against agent annotations, never an independent expert ABSA benchmark."""

import hashlib, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.aspects_clothing import analyze

root = Path(__file__).resolve().parents[1]
rows = json.loads((root / "data/absa_control.json").read_text(encoding="utf-8"))
tp = fp = fn = correct = matched = 0
details = []
for row in rows:
    pred = analyze(row["text"])
    gold = row["aspects"]
    for a in gold + pred:
        assert row["text"][a["start"] : a["end"]] == a["evidence"]
    pk = {a["aspect_key"] for a in pred}
    gk = {a["aspect_key"] for a in gold}
    tp += len(pk & gk)
    fp += len(pk - gk)
    fn += len(gk - pk)
    for k in pk & gk:
        matched += 1
        correct += {a["label"] for a in pred if a["aspect_key"] == k} == {
            a["label"] for a in gold if a["aspect_key"] == k
        }
    details.append({"id": row["id"], "expected": gold, "predicted": pred})
p = tp / (tp + fp) if tp + fp else 0
r = tp / (tp + fn) if tp + fn else 0
report = {
    "n": len(rows),
    "precision": p,
    "recall": r,
    "extraction_f1": 2 * p * r / (p + r) if p + r else 0,
    "polarity_accuracy": correct / matched if matched else None,
    "matched_pairs": matched,
    "correct_polarity_pairs": correct,
    "tp": tp,
    "fp": fp,
    "fn": fn,
    "all_spans_valid": True,
    "annotation_sha256": hashlib.sha256(
        (root / "data/absa_control.json").read_bytes()
    ).hexdigest(),
    "rules_sha256": hashlib.sha256(
        (root / "app/services/aspects_clothing.py").read_bytes()
    ).hexdigest(),
    "scope": "Диагностические 20 реальных отзывов RuReviews, размеченные агентом-разработчиком. Единственный разметчик; независимость и межэкспертное согласие не установлены. Правила могли учитывать прочитанные примеры. Это не внешняя оценка качества.",
    "details": details,
}
(root / "ml/reports/absa.json").write_text(
    json.dumps(report, ensure_ascii=False, indent=2)
)
print({k: v for k, v in report.items() if k != "details"})
