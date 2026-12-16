import io, json, sys, tempfile, time, platform, csv
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app
from app.services.imports import upload, map_import, batch

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as temp:
    app = create_app({"DATABASE": str(Path(temp) / "bench.db")})
    with app.app_context():
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["text", "source"])
        w.writerows(
            [
                [
                    f"Ткань приятная, размер не подошёл. Пример номер {i}",
                    "Синтетический нагрузочный тест",
                ]
                for i in range(5000)
            ]
        )
        data = buf.getvalue().encode()
        start = time.perf_counter()
        iid = upload(data, "benchmark.csv")
        map_import(iid, {"text": "text", "source": "source"})
        parse_time = time.perf_counter() - start
        start = time.perf_counter()
        batches = 0
        while True:
            result = batch(iid)
            batches += 1
            if result["status"] == "completed":
                break
        seconds = time.perf_counter() - start
        assert result["counts"] == {"imported": 5000, "duplicate": 0, "invalid": 0}, (
            result["counts"]
        )
        report = {
            "n": 5000,
            "batches": batches,
            "parse_and_stage_seconds": parse_time,
            "inference_and_sqlite_seconds": seconds,
            "counts": result["counts"],
            "platform": platform.platform(),
            "method": "5000 unique synthetic strings, 100-row transactional batches, real deployed model, sequential execution, temporary SQLite",
        }
        (root / "docs/qa/benchmark.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2)
        )
        print(report)
