import csv, io, json, math, secrets, sqlite3
from datetime import datetime, timezone
from urllib.parse import urlencode
from flask import Blueprint, current_app, request, render_template, jsonify, send_file
from .db import get_db, settings
from .services import imports, reports
from .services.analytics import (
    FilterSpec,
    filtered,
    summary,
    products,
    issues,
    recommendations,
    all_reviews,
    LABELS,
)
from .services.aspects import ASPECTS

bp = Blueprint("web", __name__)
PAGES = {
    "/": "Обзор",
    "/import": "Импорт отзывов",
    "/reviews": "Отзывы",
    "/products": "Товары",
    "/issues": "Центр проблем",
    "/recommendations": "Рекомендации",
    "/reports": "Отчёты",
    "/ml-lab": "ML-лаборатория",
    "/settings": "Настройки",
}
EXTRAS = {
    "review",
    "page",
    "sort",
    "status",
    "selected",
    "ids",
    "import_id",
    "tab",
    "sections",
}


def payload():
    d = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if not isinstance(d, dict):
        raise ValueError("Ожидается объект данных.")
    return d


def link(path=None, **changes):
    args = request.args.to_dict()
    args.pop("page", None)
    for k, v in changes.items():
        if v is None:
            args.pop(k, None)
        else:
            args[k] = v
    return (path or request.path) + ("?" + urlencode(args) if args else "")


@bp.app_context_processor
def helpers():
    return dict(link=link, pages=PAGES)


def page():
    path = request.path
    spec = FilterSpec.parse(request.args, EXTRAS)
    rows = filtered(spec)
    s = summary(rows)
    prods = products(rows)
    items = issues(rows, spec)
    recs = recommendations(items)
    status = request.args.get("status")
    if status:
        if status not in ["Новая", "Требует проверки", "В работе", "Решена"]:
            raise ValueError("Неизвестный статус.")
        if path == "/recommendations":
            recs = [x for x in recs if x["rec_status"] == status]
        if path == "/issues":
            items = [x for x in items if x["status"] == status]
    detail = None
    if request.args.get("review"):
        detail = next(
            (r for r in all_reviews() if str(r["id"]) == request.args["review"]), None
        )
        if not detail:
            raise LookupError("Отзыв не найден.")
    sort = request.args.get("sort", "newest")
    if sort not in ["newest", "oldest", "date", "negative", "count"]:
        raise ValueError("Неизвестная сортировка.")
    if sort == "oldest":
        rows = list(reversed(rows))
    if sort == "date":
        rows = sorted(rows, key=lambda r: r["review_date"] or "", reverse=True)
    if sort == "count":
        prods.sort(key=lambda p: -p["total"])
    if sort == "negative":
        prods.sort(key=lambda p: -(p["shares"]["negative"] or 0))
    try:
        number = int(request.args.get("page", "1"))
    except ValueError:
        raise ValueError("Неверная страница.")
    if not 1 <= number <= 100000:
        raise ValueError("Неверная страница.")
    imp = (
        imports.get_import(request.args["import_id"])
        if request.args.get("import_id")
        else None
    )
    selected = request.args.get("selected")
    item = next((i for i in items if i["key"] == selected), items[0] if items else None)
    rec = next((i for i in recs if i["key"] == selected), recs[0] if recs else None)
    ids = request.args.get("ids", "").split(",") if request.args.get("ids") else []
    if len(ids) > 4 or any(not x.isdigit() for x in ids):
        raise ValueError("Можно сравнить до четырёх товаров.")
    report = current_app.extensions["sentiment"].report
    root = current_app.config["ROOT"]
    errors = (
        json.loads((root / "ml/reports/agro/errors.json").read_text(encoding="utf-8"))
        if (root / "ml/reports/agro/errors.json").exists()
        else []
    )
    absa = (
        json.loads((root / "ml/reports/agro/absa.json").read_text(encoding="utf-8"))
        if (root / "ml/reports/agro/absa.json").exists()
        else None
    )
    return render_template(
        path.strip("/") + ".html" if path != "/" else "overview.html",
        title=PAGES[path],
        spec=spec.values,
        rows=rows[(number - 1) * 20 : number * 20],
        all_rows=rows,
        stats=s,
        products=prods,
        issues=items,
        recs=recs,
        detail=detail,
        item=item,
        rec=rec,
        number=number,
        total_pages=max(1, math.ceil(len(rows) / 20)),
        imp=imp,
        validation=imports.preview(imp["id"])
        if imp and imp["status"] == "mapped"
        else None,
        fields=imports.FIELDS,
        compare=[p for p in prods if str(p["id"]) in ids],
        evaluation=report,
        errors=errors,
        absa=absa,
        options=dict(
            products=[
                dict(r)
                for r in get_db().execute("SELECT * FROM products ORDER BY name")
            ],
            categories=[
                r[0]
                for r in get_db().execute(
                    "SELECT DISTINCT category FROM products WHERE category IS NOT NULL"
                )
            ],
            sources=[
                r[0]
                for r in get_db().execute(
                    "SELECT DISTINCT source FROM reviews WHERE source IS NOT NULL"
                )
            ],
        ),
    )


for path in PAGES:
    bp.add_url_rule(
        path, endpoint="page_" + (path.strip("/") or "overview"), view_func=page
    )


@bp.post("/api/imports")
def upload():
    f = request.files.get("file")
    if not f or not f.filename:
        raise ValueError("Выберите файл.")
    iid = imports.upload(f.read(), f.filename, request.form.get("sheet") or None)
    return jsonify(id=iid, url="/import?import_id=" + iid)


@bp.get("/api/imports/<iid>")
@bp.get("/api/imports/<iid>/progress")
def import_info(iid):
    imp = imports.get_import(iid)
    imp["rows_json"]["rows"] = imp["rows_json"]["rows"][:10]
    return jsonify(imp)


@bp.post("/api/imports/<iid>/mapping")
def mapping(iid):
    imports.map_import(iid, payload().get("mapping"))
    return jsonify(ok=True)


@bp.post("/api/imports/<iid>/start")
def start(iid):
    imp = imports.batch(iid)
    return jsonify(
        status=imp["status"],
        processed=imp["processed"],
        total=imp["total"],
        counts=imp["counts"],
    )


@bp.get("/imports/<iid>/errors.csv")
def import_errors(iid):
    imp = imports.get_import(iid)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["row", "status", "error"])
    w.writerows(
        [r["row"], r["status"], r.get("error", "")] for r in imp["results_json"]
    )
    return send_file(
        io.BytesIO(("\ufeff" + out.getvalue()).encode()),
        mimetype="text/csv",
        as_attachment=True,
        download_name="import-results.csv",
    )


@bp.get("/sample/<fmt>")
def sample(fmt):
    if fmt == "agro":
        return send_file(current_app.config["ROOT"] / "data/demo/reviews_agro.csv",as_attachment=True)
    if fmt not in ["csv", "xlsx"]:
        raise LookupError("Файл не найден.")
    return send_file(
        current_app.config["ROOT"] / f"data/demo/reviews_synthetic.{fmt}",
        as_attachment=True,
    )


@bp.post("/api/reviews")
def add_review():
    rid = imports.insert_review(payload(), skip=True)
    get_db().commit()
    return jsonify(id=rid, duplicate=rid is None)


@bp.get("/api/reviews")
def reviews_api():
    spec = FilterSpec.parse(request.args, {"page"})
    rows = filtered(spec)
    try:
        n = int(request.args.get("page", "1"))
    except ValueError:
        raise ValueError("Неверная страница.")
    if not 1 <= n <= 100000:
        raise ValueError("Неверная страница.")
    return jsonify(data=rows[(n - 1) * 20 : n * 20], total=len(rows), page=n)


@bp.get("/api/reviews/<int:rid>")
def review_api(rid):
    r = next((r for r in all_reviews() if r["id"] == rid), None)
    if not r:
        raise LookupError("Отзыв не найден.")
    return jsonify(r)


@bp.post("/api/reviews/<int:rid>/corrections")
def correct(rid):
    d = payload()
    r = next((r for r in all_reviews() if r["id"] == rid), None)
    if not r:
        raise LookupError("Отзыв не найден.")
    if d.get("label") not in LABELS:
        raise ValueError("Выберите тональность.")
    if len(d.get("reason", "")) > 500:
        raise ValueError("Причина длиннее 500 символов.")
    aspects = d.get("aspects")
    if aspects is None and r["correction"] and r["correction"]["aspects"]:
        aspects = json.loads(r["correction"]["aspects"])
    if aspects is not None:
        if not isinstance(aspects, list) or len(aspects) > 100:
            raise ValueError("Неверный список аспектов.")
        for a in aspects:
            if (
                not isinstance(a, dict)
                or a.get("aspect_key") not in ASPECTS
                or a.get("label") not in LABELS
            ):
                raise ValueError("Неверный аспект.")
            if (
                not isinstance(a.get("start"), int)
                or not isinstance(a.get("end"), int)
                or not 0 <= a["start"] < a["end"] <= len(r["original_text"])
            ):
                raise ValueError("Неверные границы цитаты.")
            if r["original_text"][a["start"] : a["end"]] != a.get("evidence"):
                raise ValueError("Цитата не совпадает с оригиналом.")
            a.update(
                name=ASPECTS[a["aspect_key"]][0], method="manual", needs_review=False
            )
    get_db().execute(
        "INSERT INTO corrections(review_id,label,aspects,reason) VALUES(?,?,?,?)",
        (
            rid,
            d["label"],
            json.dumps(aspects, ensure_ascii=False) if aspects is not None else None,
            d.get("reason", ""),
        ),
    )
    get_db().commit()
    return jsonify(ok=True)


@bp.post("/api/<kind>/<key>/status")
def update_status(kind, key):
    if kind not in ["issues", "recommendations"]:
        raise LookupError("Не найдено.")
    if (
        not __import__("re").fullmatch(r"(all|[1-9][0-9]*):[a-z]+", key)
        or key.split(":")[1] not in ASPECTS
    ):
        raise ValueError("Неверный ключ.")
    scope, aspect = key.split(":")
    spec = FilterSpec({"product_id": scope} if scope != "all" else {})
    if not any(x["key"] == key for x in issues(filtered(spec), spec)):
        raise ValueError("У этой проблемы нет доказательств.")
    d = payload()
    status = d.get("status")
    if status not in ["Новая", "Требует проверки", "В работе", "Решена"]:
        raise ValueError("Неверный статус.")
    db = get_db()
    if kind == "issues":
        db.execute(
            "INSERT INTO issue_states(key,status) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET status=excluded.status,updated_at=CURRENT_TIMESTAMP",
            (key, status),
        )
    else:
        checked = d.get("checked", [])
        if not isinstance(checked, list) or any(
            type(x) is not int or x not in [0, 1, 2] for x in checked
        ):
            raise ValueError("Неверный чек-лист.")
        db.execute(
            "INSERT INTO recommendation_states VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET status=excluded.status,checked=excluded.checked",
            (key, status, json.dumps(sorted(set(checked)))),
        )
    db.commit()
    return jsonify(ok=True)


@bp.get("/api/analytics/overview")
def overview_api():
    spec = FilterSpec.parse(request.args)
    rs = filtered(spec)
    return jsonify(**summary(rs), products=products(rs), issues=issues(rs, spec))


@bp.get("/api/models/current")
def model_info():
    return jsonify(current_app.extensions["sentiment"].report)


@bp.post("/api/models/predict")
def predict():
    return jsonify(
        current_app.extensions["sentiment"].predict(
            payload().get("text"), settings()["threshold"]
        )
    )


@bp.post("/api/settings")
def save_settings():
    d = payload()
    if not isinstance(d.get("name"), str):
        raise ValueError("Название должно быть строкой.")
    name = d["name"].strip()
    if not 1 <= len(name) <= 60:
        raise ValueError("Название: 1–60 символов.")
    try:
        threshold = float(d.get("threshold"))
    except (ValueError, TypeError):
        raise ValueError("Неверный порог.")
    if not 0 <= threshold <= 1:
        raise ValueError("Порог: от 0 до 1.")
    if d.get("duplicate_policy") not in ["skip", "keep"]:
        raise ValueError("Неизвестная политика дубликатов.")
    db = get_db()
    for k, v in {
        "name": name,
        "threshold": threshold,
        "duplicate_policy": d["duplicate_policy"],
    }.items():
        db.execute(
            "UPDATE settings SET value=? WHERE key=?",
            (json.dumps(v, ensure_ascii=False), k),
        )
    db.commit()
    return jsonify(ok=True)


@bp.post("/settings/backup")
def backup():
    folder = current_app.config["BACKUP_DIR"]
    folder.mkdir(exist_ok=True)
    p = folder / (
        "backup-"
        + datetime.now().strftime("%Y%m%d-%H%M%S")
        + "-"
        + secrets.token_hex(3)
        + ".db"
    )
    dest = sqlite3.connect(p)
    get_db().backup(dest)
    dest.close()
    return send_file(p, as_attachment=True, download_name=p.name)


@bp.post("/api/data/clear")
def clear_data():
    if payload().get("confirmation") != "УДАЛИТЬ":
        raise ValueError("Введите УДАЛИТЬ для подтверждения.")
    folder = current_app.config["BACKUP_DIR"]
    folder.mkdir(exist_ok=True)
    p = folder / ("before-clear-" + secrets.token_hex(6) + ".db")
    dest = sqlite3.connect(p)
    get_db().backup(dest)
    dest.close()
    db = get_db()
    with db:
        for table in [
            "corrections",
            "predictions",
            "reviews",
            "products",
            "imports",
            "issue_states",
            "recommendation_states",
        ]:
            db.execute("DELETE FROM " + table)
    return jsonify(ok=True, backup=p.name)


@bp.get("/reports/export/<fmt>")
def export(fmt):
    spec = FilterSpec.parse(request.args, {"sections"})
    rows = filtered(spec)
    data, mime = reports.export(rows, fmt)
    return send_file(
        io.BytesIO(data),
        mimetype=mime,
        as_attachment=True,
        download_name="reviewtone." + fmt,
    )


@bp.get("/reports/print")
def print_report():
    spec = FilterSpec.parse(request.args, {"sections"})
    rows = filtered(spec)
    items = issues(rows, spec)
    sections = request.args.get(
        "sections", "metrics,tone,issues,recommendations"
    ).split(",")
    if set(sections) - {"metrics", "tone", "issues", "recommendations"}:
        raise ValueError("Неизвестный раздел.")
    return render_template(
        "print.html",
        title="Анализ отзывов",
        stats=summary(rows),
        issues=items,
        recs=recommendations(items),
        spec=spec.values,
        sections=sections,
        created=datetime.now(timezone.utc).isoformat(),
    )
