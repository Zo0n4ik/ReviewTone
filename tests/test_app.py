import csv, io, json, sys
from pathlib import Path
import pytest
from openpyxl import Workbook, load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app
from app.db import get_db
from app.services.imports import parse_file
from app.services.aspects import analyze
from app.services.reports import safe_cell

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def engine():
    from app.services.sentiment import Sentiment

    return Sentiment(ROOT)


@pytest.fixture
def app(tmp_path, engine):
    a = create_app(
        {
            "TESTING": True,
            "DATABASE": str(tmp_path / "test.db"),
            "BACKUP_DIR": tmp_path / "backups",
        }
    )
    a.extensions["sentiment"] = engine
    return a


@pytest.fixture
def client(app):
    c = app.test_client()
    c.get("/")
    return c


def headers(c):
    with c.session_transaction() as s:
        return {"X-CSRF-Token": s["csrf"]}


def post(c, url, data):
    return c.post(url, json=data, headers=headers(c))


def upload(c, data=None, filename="reviews.csv", mapping=None):
    data = data or (ROOT / "data/demo/reviews_synthetic.csv").read_bytes()
    r = c.post(
        "/api/imports", headers=headers(c), data={"file": (io.BytesIO(data), filename)}
    )
    assert r.status_code == 200, r.json
    iid = r.json["id"]
    mapping = mapping or {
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
        post(c, f"/api/imports/{iid}/mapping", {"mapping": mapping}).status_code == 200
    )
    return iid


def seed(c):
    iid = upload(c)
    r = post(c, f"/api/imports/{iid}/start", {})
    assert r.status_code == 200, r.json
    assert r.json["counts"]["imported"] == 24
    return iid


@pytest.mark.parametrize(
    "url",
    [
        "/",
        "/import",
        "/reviews",
        "/products",
        "/issues",
        "/recommendations",
        "/reports",
        "/ml-lab",
        "/settings",
    ],
)
def test_empty_pages(client, url):
    assert client.get(url).status_code == 200


def test_e2e(client):
    iid = seed(client)
    assert (
        post(client, f"/api/imports/{iid}/start", {}).json["counts"]["imported"] == 24
    )
    iid2 = upload(client)
    assert (
        post(client, f"/api/imports/{iid2}/start", {}).json["counts"]["duplicate"] == 24
    )
    s = client.get("/api/analytics/overview").json
    assert s["total"] == 24
    assert sum(s["counts"].values()) == s["classified"]
    for x in s["issues"]:
        assert x["count"] == len({r["id"] for r in x["evidence"]})
    for url in [
        "/",
        "/reviews?review=1",
        "/products",
        "/issues",
        "/recommendations",
        "/reports",
        "/reports/print",
    ]:
        assert client.get(url).status_code == 200, url


def test_correction(app, client):
    seed(client)
    r = client.get("/api/reviews/1").json
    original = r["prediction"]
    target = "positive" if r["label"] != "positive" else "negative"
    assert (
        post(
            client,
            "/api/reviews/1/corrections",
            {"label": target, "reason": "Проверено"},
        ).status_code
        == 200
    )
    r = app.test_client().get("/api/reviews/1").json
    assert r["label"] == target and r["prediction"] == original
    with app.app_context():
        assert get_db().execute("SELECT count(*) FROM corrections").fetchone()[0] == 1


def test_filters(client):
    seed(client)
    r = client.get(
        "/api/reviews?query=КУРТКА&product_id=1&source=Синтетическое демо&from=2026-12-01"
    ).json
    assert r["total"] > 0 and all(
        "куртка" in x["original_text"].casefold() for x in r["data"]
    )
    assert client.get("/api/reviews?query=%27%20OR%201=1--").json["total"] == 0
    for url in [
        "/api/reviews?surprise=1",
        "/api/reviews?page=0",
        "/api/analytics/overview?from=2026-13-05",
    ]:
        assert client.get(url).status_code == 422


def test_nulls(client):
    assert (
        post(
            client, "/api/reviews", {"text": "Кофе вкусный, но упаковка порвана."}
        ).status_code
        == 200
    )
    r = client.get("/api/reviews").json["data"][0]
    assert r["review_date"] is None and r["product_id"] is None and r["rating"] is None
    s = client.get("/api/analytics/overview?from=2026-01-01").json
    assert s["total"] == 0 and s["shares"]["positive"] is None
    assert client.get("/api/analytics/overview").json["missing_dates"] == 1


def test_security(client):
    assert (
        client.post("/api/reviews", json={"text": "Отличная ткань"}).status_code == 400
    )
    r = post(
        client, "/api/reviews", {"text": "<script>alert(1)</script> Ткань хорошая"}
    )
    rid = r.json["id"]
    page = client.get(f"/reviews?review={rid}").text
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;" in page
    assert client.get("/", headers={"Host": "evil.example"}).status_code == 400


def test_partial_import(client):
    data = "text,review_date,rating\nХорошая ткань,,\n,2026-01-01,3\nПлохая ткань,not-date,7\n"
    iid = upload(
        client,
        data.encode(),
        "partial.csv",
        {"text": "text", "review_date": "review_date", "rating": "rating"},
    )
    assert post(client, f"/api/imports/{iid}/start", {}).json["counts"] == {
        "imported": 1,
        "invalid": 2,
        "duplicate": 0,
    }
    assert client.get(f"/imports/{iid}/errors.csv").status_code == 200


def test_parsers(client):
    b = Workbook()
    b.active.append(["text"])
    b.active.append(["Ткань прекрасная"])
    out = io.BytesIO()
    b.save(out)
    iid = upload(client, out.getvalue(), "test.xlsx", {"text": "text"})
    assert post(client, f"/api/imports/{iid}/start", {}).json["counts"]["imported"] == 1
    for data, name in [
        (b"garbage", "a.xlsx"),
        (b"abc", "a.exe"),
        (b"\xff\xfe", "a.csv"),
    ]:
        assert (
            client.post(
                "/api/imports",
                headers=headers(client),
                data={"file": (io.BytesIO(data), name)},
            ).status_code
            == 422
        )
    for data in [b"a" * (10 * 1024 * 1024 + 1), b"text,text\na,b"]:
        with pytest.raises(ValueError):
            parse_file(data, "x.csv")


def test_states(client):
    seed(client)
    x = client.get("/api/analytics/overview").json["issues"][0]
    assert (
        post(
            client, f"/api/issues/{x['key']}/status", {"status": "В работе"}
        ).status_code
        == 200
    )
    assert any(
        i["status"] == "В работе"
        for i in client.get("/api/analytics/overview").json["issues"]
    )
    assert (
        post(
            client,
            f"/api/recommendations/{x['key']}/status",
            {"status": "В работе", "checked": [0, 2]},
        ).status_code
        == 200
    )
    before = client.get("/api/reviews/1").json["prediction"]
    assert (
        post(
            client,
            "/api/settings",
            {"name": "Тест", "threshold": 1, "duplicate_policy": "skip"},
        ).status_code
        == 200
    )
    assert (
        client.get("/api/analytics/overview").json["needs_review"] == 24
        and client.get("/api/reviews/1").json["prediction"] == before
    )
    assert (
        post(
            client,
            "/api/settings",
            {"name": "", "threshold": 2, "duplicate_policy": "skip"},
        ).status_code
        == 422
    )


def test_exports(client):
    seed(client)
    post(
        client,
        "/api/reviews",
        {
            "text": ' =HYPERLINK("https://example.com") Хорошая ткань',
            "source": "экспорт",
        },
    )
    r = client.get("/reports/export/csv?source=экспорт")
    assert r.status_code == 200
    rows = list(csv.reader(io.StringIO(r.data.decode("utf-8-sig")), delimiter=";"))
    assert len(rows) == 2 and rows[1][1].startswith("'")
    r = client.get("/reports/export/xlsx?source=экспорт")
    b = load_workbook(io.BytesIO(r.data))
    assert b.active["B2"].data_type == "s"
    for v in ["=A1", "+1", "-1", "@foo", "\t=1", " \n=1"]:
        assert safe_cell(v).startswith("'")


def test_model(engine):
    r = engine.predict("Кофе вкусный, но упаковка порвана.")
    assert set(r["probabilities"]) == {"negative", "neutral", "positive"}
    assert abs(sum(r["probabilities"].values()) - 1) < 1e-8
    assert r["mixed"]
    text = "  Кофе вкусный, но упаковка порвана.  "
    for a in analyze(text):
        assert text[a["start"] : a["end"]] == a["evidence"]
    assert analyze("Вкус не плохой")[0]["label"] == "positive"
    with pytest.raises(ValueError):
        engine.predict("123 😁")
    assert engine.predict("фывапролджэ жщъьэю")["label"] is None


def test_missing_model(client, app, monkeypatch):
    seed(client)
    monkeypatch.setattr(app.extensions["sentiment"], "model", None)
    assert (
        client.get("/reviews").status_code == 200
        and post(client, "/api/models/predict", {"text": "Ткань хорошая"}).status_code
        == 503
    )


def test_metrics():
    report = json.loads((ROOT / "ml/reports/evaluation.json").read_text(encoding="utf-8"))
    split = json.loads((ROOT / "ml/reports/split.json").read_text(encoding="utf-8"))
    sets = [set(v) for v in split.values()]
    for i, a in enumerate(sets):
        for b in sets[i + 1 :]:
            assert not a & b
    for m in report["models"].values():
        matrix = m["matrix"]
        n = sum(map(sum, matrix))
        assert n == report["counts"]["test"]
        assert sum(matrix[i][i] for i in range(3)) / n == pytest.approx(m["accuracy"])


def test_backup_cancel(client):
    seed(client)
    r = client.post("/settings/backup", data={"csrf": headers(client)["X-CSRF-Token"]})
    assert r.data.startswith(b"SQLite format 3")
    assert post(client, "/api/data/clear", {"confirmation": "нет"}).status_code == 422
    assert client.get("/api/analytics/overview").json["total"] == 24


def test_mapping_rejected_and_preview(client):
    r = client.post(
        "/api/imports",
        headers=headers(client),
        data={"file": (io.BytesIO(b"a,b\nabc,def"), "x.csv")},
    )
    iid = r.json["id"]
    assert (
        post(
            client,
            f"/api/imports/{iid}/mapping",
            {"mapping": {"a": "text", "b": "text"}},
        ).status_code
        == 422
    )
    assert post(client, f"/api/imports/{iid}/start", {}).status_code == 422
    iid = upload(client)
    page = client.get("/import?import_id=" + iid)
    assert page.status_code == 200 and "После сопоставления" in page.text


def test_aspect_correction(client):
    post(client, "/api/reviews", {"text": "Кофе вкусный, но упаковка порвана."})
    r = client.get("/api/reviews/1").json
    original = r["prediction"]
    aspects = r["aspects"]
    aspects[0]["label"] = "negative"
    assert (
        post(
            client,
            "/api/reviews/1/corrections",
            {"label": "negative", "aspects": aspects},
        ).status_code
        == 200
    )
    assert (
        post(client, "/api/reviews/1/corrections", {"label": "neutral"}).status_code
        == 200
    )
    r = client.get("/api/reviews/1").json
    assert r["aspects"][0]["label"] == "negative" and r["prediction"] == original
    aspects[0]["evidence"] = "Выдуманная цитата"
    assert (
        post(
            client,
            "/api/reviews/1/corrections",
            {"label": "positive", "aspects": aspects},
        ).status_code
        == 422
    )


def test_batch_resume(client):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["text"])
    w.writerows([["Ткань хорошая, номер " + str(i)] for i in range(105)])
    iid = upload(client, buf.getvalue().encode(), "batch.csv", {"text": "text"})
    r = post(client, f"/api/imports/{iid}/start", {}).json
    assert r["processed"] == 100 and r["status"] == "processing"
    r = post(client, f"/api/imports/{iid}/start", {}).json
    assert r["processed"] == 105 and r["status"] == "completed"
    assert (
        client.get("/api/reviews?page=6").json["data"]
        and len(client.get("/api/reviews?page=6").json["data"]) == 5
    )


def test_xlsx_limits_and_formulas():
    import zipfile

    z = io.BytesIO()
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as f:
        f.writestr("huge.xml", "x" * (16 * 1024 * 1024))
    with pytest.raises(ValueError):
        parse_file(z.getvalue(), "bomb.xlsx")
    b = Workbook()
    b.active.append(["text"])
    b.active.append(["=1+1"])
    out = io.BytesIO()
    b.save(out)
    assert parse_file(out.getvalue(), "formula.xlsx")[1][0][0] == "=1+1"
    with pytest.raises(ValueError):
        parse_file(("text\n" + "a\n" * 5001).encode(), "too-many.csv")


def test_restore_and_schema_version(client, app, tmp_path):
    from restore import restore
    import sqlite3

    seed(client)
    r = client.post("/settings/backup", data={"csrf": headers(client)["X-CSRF-Token"]})
    backup = tmp_path / "backup.db"
    backup.write_bytes(r.data)
    target = tmp_path / "restored.db"
    restore(backup, target)
    db = sqlite3.connect(target)
    assert db.execute("SELECT count(*) FROM reviews").fetchone()[0] == 24
    assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    db.close()
    restore(backup, target)
    assert list(tmp_path.glob("restored.db.before-restore-*"))
    from app.db import init_db

    init_db(target)
    db = sqlite3.connect(target)
    assert db.execute("SELECT count(*) FROM reviews").fetchone()[0] == 24
    db.close()


def test_checksum(tmp_path):
    from app.services.sentiment import Sentiment

    (tmp_path / "ml/reports").mkdir(parents=True)
    (tmp_path / "ml/artifacts").mkdir()
    (tmp_path / "ml/reports/evaluation.json").write_text(
        json.dumps({"model_sha256": "invalid"})
    )
    (tmp_path / "ml/artifacts/model.joblib").write_bytes(b"not a pickle")
    engine = Sentiment(tmp_path)
    assert engine.model is None


def test_absa_report_integrity():
    import hashlib

    report = json.loads((ROOT / "ml/reports/absa.json").read_text(encoding="utf-8"))
    assert report["all_spans_valid"]
    assert (
        report["rules_sha256"]
        == hashlib.sha256(
            (ROOT / "app/services/aspects_clothing.py").read_bytes()
        ).hexdigest()
    )
