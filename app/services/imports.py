import csv, hashlib, io, json, re, unicodedata, uuid, zipfile
from datetime import date, datetime
from pathlib import Path
from openpyxl import load_workbook
from flask import current_app
from ..db import get_db, settings

FIELDS = {
    "text": "Текст отзыва",
    "product_name": "Товар",
    "product_id": "Артикул",
    "category": "Категория",
    "review_date": "Дата",
    "rating": "Оценка",
    "source": "Источник",
}
MAX_ROWS = 5000


def parse_file(data, filename, sheet=None):
    if len(data) > 10 * 1024 * 1024:
        raise ValueError("Лимит файла — 10 МБ.")
    ext = Path(filename).suffix.lower()
    if ext == ".csv":
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValueError("Сохраните CSV в UTF-8. Кодировка не определена.")
        try:
            dialect = csv.Sniffer().sniff(text[:8192], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        try:
            rows = list(csv.reader(io.StringIO(text), dialect, strict=True))
        except csv.Error:
            raise ValueError("Повреждён CSV.")
    elif ext == ".xlsx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                info = z.infolist()
                if (
                    len(info) > 1000
                    or sum(i.file_size for i in info) > 40 * 1024 * 1024
                    or any(i.file_size > 15 * 1024 * 1024 for i in info)
                ):
                    raise ValueError("Слишком большой распакованный XLSX.")
            book = load_workbook(
                io.BytesIO(data), read_only=True, data_only=False, keep_links=False
            )
            if len(book.sheetnames) > 1 and not sheet:
                raise ValueError(
                    "В книге несколько листов. Укажите лист: "
                    + ", ".join(book.sheetnames)
                )
            if sheet and sheet not in book.sheetnames:
                raise ValueError("Такого листа нет.")
            ws = book[sheet] if sheet else book.active
            rows = []
            for row in ws.iter_rows():
                if len(rows) > MAX_ROWS:
                    raise ValueError("Лимит — 5000 строк.")
                if len(row) > 40:
                    raise ValueError("Лимит — 40 колонок.")
                rows.append(
                    [
                        v.value.isoformat()[:10]
                        if isinstance(v.value, (datetime, date))
                        else str(v.value)
                        if v.value is not None
                        else ""
                        for v in row
                    ]
                )
            book.close()
        except (zipfile.BadZipFile, KeyError, OSError):
            raise ValueError("Повреждён XLSX.")
    else:
        raise ValueError("Поддерживаются только CSV и XLSX.")
    if not rows or len(rows) < 2:
        raise ValueError("В файле нет строк данных.")
    if len(rows) > MAX_ROWS + 1 or len(rows[0]) > 40:
        raise ValueError("Лимит — 5000 строк и 40 колонок.")
    headers = [str(x).strip() for x in rows[0]]
    if not all(headers) or len(set(headers)) != len(headers):
        raise ValueError("Заголовки должны быть непустыми и уникальными.")
    if any(len(x) > 200 for x in headers):
        raise ValueError("Слишком длинный заголовок.")
    if any(len(x) > 10000 for row in rows[1:] for x in row):
        raise ValueError("Ячейка превышает 10000 символов.")
    return headers, rows[1:]


def upload(data, filename, sheet=None):
    headers, rows = parse_file(data, filename, sheet)
    iid = uuid.uuid4().hex
    mapping = {h: h for h in headers if h in FIELDS}
    if "review" in headers:
        mapping["review"] = "text"
    if "review_text" in headers:
        mapping["review_text"] = "text"
    db = get_db()
    db.execute(
        "INSERT INTO imports(id,filename,content_hash,status,mapping,rows_json,results_json) VALUES(?,?,?,?,?,?,?)",
        (
            iid,
            Path(filename.replace("\\", "/")).name[:160],
            hashlib.sha256(data).hexdigest(),
            "uploaded",
            json.dumps(mapping),
            json.dumps({"headers": headers, "rows": rows}, ensure_ascii=False),
            "[]",
        ),
    )
    db.commit()
    return iid


def get_import(iid):
    r = get_db().execute("SELECT * FROM imports WHERE id=?", (iid,)).fetchone()
    if not r:
        raise LookupError("Импорт не найден.")
    d = dict(r)
    for k in ["mapping", "rows_json", "results_json"]:
        d[k] = json.loads(d[k])
    d["total"] = len(d["rows_json"]["rows"])
    d["processed"] = len(d["results_json"])
    d["counts"] = {
        s: sum(r["status"] == s for r in d["results_json"])
        for s in ["imported", "duplicate", "invalid"]
    }
    return d


def map_import(iid, mapping):
    imp = get_import(iid)
    if imp["processed"]:
        raise ValueError("Сопоставление нельзя менять после начала обработки.")
    if not isinstance(mapping, dict) or any(
        k not in imp["rows_json"]["headers"] or v not in FIELDS
        for k, v in mapping.items()
    ):
        raise ValueError("Неверные поля.")
    if list(mapping.values()).count("text") != 1 or len(set(mapping.values())) != len(
        mapping
    ):
        raise ValueError("Выберите текст и исключите повторные назначения.")
    db = get_db()
    db.execute(
        "UPDATE imports SET mapping=?,status=? WHERE id=?",
        (json.dumps(mapping), "mapped", iid),
    )
    db.commit()


def validate(row):
    text = row.get("text", "")
    if not isinstance(text, str):
        raise ValueError("Текст должен быть строкой.")
    if any(
        row.get(k) is not None and not isinstance(row.get(k), str)
        for k in ["product_name", "product_id", "category", "source", "review_date"]
    ):
        raise ValueError("Метаданные должны быть строками.")
    if not 3 <= len(text) <= 3000 or not re.search("[а-яА-ЯёЁ]", text):
        raise ValueError("Текст: 3–3000 символов, требуется кириллица.")
    for k in ["product_name", "product_id", "category", "source"]:
        if len(row.get(k, "") or "") > 200:
            raise ValueError("Поле " + FIELDS[k] + " длиннее 200 символов.")
    d = row.get("review_date") or None
    if d:
        try:
            date.fromisoformat(d)
        except ValueError:
            raise ValueError("Дата должна быть ГГГГ-ММ-ДД.")
    rating = row.get("rating") or None
    if rating:
        try:
            rating = int(rating)
        except (ValueError, TypeError):
            raise ValueError("Оценка должна быть целым числом 1–5.")
        if rating not in range(1, 6):
            raise ValueError("Оценка должна быть 1–5.")
    return dict(row, review_date=d, rating=rating, text=text)


def fingerprint(row):
    norm = lambda x: re.sub(
        r"\s+", " ", unicodedata.normalize("NFKC", str(x or "")).casefold()
    ).strip()
    return hashlib.sha256(
        json.dumps(
            [
                norm(row.get(k))
                for k in ["text", "product_id", "product_name", "source", "review_date"]
            ],
            ensure_ascii=False,
        ).encode()
    ).hexdigest()


def insert_review(row, import_id=None, source_row=None, skip=True):
    row = validate(row)
    db = get_db()
    fp = fingerprint(row)
    if (
        skip
        and db.execute("SELECT 1 FROM reviews WHERE fingerprint=?", (fp,)).fetchone()
    ):
        return None
    prediction = current_app.extensions["sentiment"].predict(
        row["text"], settings()["threshold"]
    )
    pid = None
    if row.get("product_name") or row.get("product_id"):
        source = row.get("source") or ""
        external = row.get("product_id") or "name:" + row["product_name"]
        db.execute(
            "INSERT OR IGNORE INTO products(name,category,source,external_id) VALUES(?,?,?,?)",
            (
                row.get("product_name") or row["product_id"],
                row.get("category"),
                source,
                external,
            ),
        )
        pid = db.execute(
            "SELECT id FROM products WHERE source=? AND external_id=?",
            (source, external),
        ).fetchone()[0]
    cur = db.execute(
        "INSERT INTO reviews(original_text,product_id,review_date,rating,source,import_id,source_row,fingerprint) VALUES(?,?,?,?,?,?,?,?)",
        (
            row["text"],
            pid,
            row["review_date"],
            row["rating"],
            row.get("source") or None,
            import_id,
            source_row,
            fp,
        ),
    )
    rid = cur.lastrowid
    db.execute(
        "INSERT INTO predictions(review_id,payload) VALUES(?,?)",
        (rid, json.dumps(prediction, ensure_ascii=False)),
    )
    return rid


def batch(iid):
    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    try:
        imp = get_import(iid)
        if imp["status"] not in ["mapped", "processing", "completed"]:
            raise ValueError("Сначала подтвердите сопоставление.")
        results = imp["results_json"]
        headers = imp["rows_json"]["headers"]
        rows = imp["rows_json"]["rows"]
        skip = settings()["duplicate_policy"] == "skip"
        for i in range(len(results), min(len(results) + 100, len(rows))):
            raw = rows[i]
            row = {
                field: raw[headers.index(col)] if headers.index(col) < len(raw) else ""
                for col, field in imp["mapping"].items()
            }
            try:
                if len(raw) != len(headers):
                    raise ValueError("Количество ячеек не соответствует заголовку.")
                rid = insert_review(row, iid, i + 2, skip)
                results.append(
                    {
                        "row": i + 2,
                        "status": "imported" if rid else "duplicate",
                        "review_id": rid,
                    }
                )
            except ValueError as e:
                results.append({"row": i + 2, "status": "invalid", "error": str(e)})
        status = "completed" if len(results) == len(rows) else "processing"
        db.execute(
            "UPDATE imports SET results_json=?,status=? WHERE id=?",
            (json.dumps(results, ensure_ascii=False), status, iid),
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return get_import(iid)


def preview(iid):
    imp = get_import(iid)
    headers = imp["rows_json"]["headers"]
    result = []
    counts = {"valid": 0, "invalid": 0, "duplicates": 0}
    seen = {r[0] for r in get_db().execute("SELECT fingerprint FROM reviews")}
    for i, raw in enumerate(imp["rows_json"]["rows"]):
        row = {
            field: raw[headers.index(col)] if headers.index(col) < len(raw) else ""
            for col, field in imp["mapping"].items()
        }
        try:
            if len(raw) != len(headers):
                raise ValueError("Количество ячеек не соответствует заголовку.")
            row = validate(row)
            fp = fingerprint(row)
            duplicate = fp in seen
            seen.add(fp)
            counts["valid"] += 1
            counts["duplicates"] += int(duplicate)
            entry = dict(
                row=i + 2, data=row, status="Возможный дубль" if duplicate else "Готово"
            )
        except ValueError as e:
            counts["invalid"] += 1
            entry = dict(row=i + 2, data=row, status=str(e))
        if i < 10:
            result.append(entry)
    return dict(counts=counts, rows=result)
