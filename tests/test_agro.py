import gzip, json, sys, tempfile
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app
from app.services.aspects import analyze
from app.services.sentiment import Sentiment

ROOT = Path(__file__).resolve().parents[1]


def test_group_split_and_metrics():
    rows = json.load(gzip.open(ROOT / "data/agro/food_reviews.json.gz", "rt", encoding="utf-8"))
    byid = {r["review_id"]: r for r in rows}
    split = json.loads((ROOT / "ml/reports/agro/split.json").read_text(encoding="utf-8"))
    groups = {k: {byid[i]["product_id"] for i in v} for k, v in split.items()}
    assert not groups["train"] & groups["test"]
    assert not groups["validation"] & groups["test"]
    assert not groups["train"] & groups["validation"]
    hashes = {k: {byid[i]["key"] for i in v} for k, v in split.items()}
    assert not hashes["train"] & hashes["test"]
    report = json.loads((ROOT / "ml/reports/agro/evaluation.json").read_text(encoding="utf-8"))
    assert report["selected"] == max(
        report["experiments"],
        key=lambda x: report["experiments"][x]["validation"]["macro_f1"],
    )
    for m in report["comparison"].values():
        n = sum(map(sum, m["matrix"]))
        assert n == report["test_n"]
        assert sum(m["matrix"][i][i] for i in range(3)) / n == pytest.approx(
            m["accuracy"]
        )


def test_agro_spans():
    text = "Упаковка порвана, но кофе вкусный. Срок годности истёк."
    mentions = analyze(text)
    for a in mentions:
        assert text[a["start"] : a["end"]] == a["evidence"]
        assert a["needs_review"]
    assert any(
        a["aspect_key"] == "packaging" and a["label"] == "negative" for a in mentions
    )
    assert any(
        a["aspect_key"] == "taste" and a["label"] == "positive" for a in mentions
    )


def test_food_pipeline_and_import(tmp_path):
    app = create_app(
        {
            "TESTING": True,
            "DATABASE": str(tmp_path / "agro.db"),
            "BACKUP_DIR": tmp_path / "backups",
        }
    )
    client = app.test_client()
    client.get("/")
    with client.session_transaction() as s:
        h = {"X-CSRF-Token": s["csrf"]}
    import io

    r = client.post(
        "/api/imports",
        headers=h,
        data={
            "file": (
                io.BytesIO((ROOT / "data/demo/reviews_agro.csv").read_bytes()),
                "agro.csv",
            )
        },
    )
    assert r.status_code == 200
    iid = r.json["id"]
    mapping = {
        k: k
        for k in [
            "text",
            "product_id",
            "product_name",
            "category",
            "review_date",
            "rating",
            "source",
        ]
    }
    assert (
        client.post(
            f"/api/imports/{iid}/mapping", headers=h, json={"mapping": mapping}
        ).status_code
        == 200
    )
    r = client.post(f"/api/imports/{iid}/start", headers=h, json={})
    assert r.json["counts"]["imported"] == 60, r.json
    for url in [
        "/",
        "/reviews?review=1",
        "/products",
        "/issues",
        "/recommendations",
        "/reports",
        "/ml-lab",
        "/settings",
        "/reports/print",
        "/reports/export/csv",
        "/reports/export/xlsx",
    ]:
        assert client.get(url).status_code == 200, url
    r = client.post(
        "/api/models/predict",
        headers=h,
        json={"text": "Кофе вкусный, но упаковка порвана."},
    )
    assert r.status_code == 200 and r.json["domain"] == "food-feedback"
    assert r.json["mixed"]
    assert r.json["review_required"]
