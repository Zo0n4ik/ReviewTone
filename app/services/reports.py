import csv, io, json, re
from openpyxl import Workbook


def safe_cell(value):
    s = "" if value is None else str(value)
    return "'" + s if re.match(r"^[\s\x00-\x1f]*[=+@-]", s) else s


def export(rows, format):
    headers = [
        "id",
        "text",
        "product",
        "date",
        "rating",
        "source",
        "effective_label",
        "original_label",
        "mixed",
        "review_required",
        "model_version",
        "aspects",
    ]
    values = [
        [
            r["id"],
            r["original_text"],
            r["product_name"],
            r["review_date"],
            r["rating"],
            r["source"],
            r["label"],
            r["prediction"].get("label"),
            r["mixed"],
            r["review_required"],
            r["prediction"].get("version"),
            json.dumps(r["aspects"], ensure_ascii=False),
        ]
        for r in rows
    ]
    if format == "csv":
        out = io.StringIO()
        w = csv.writer(out, delimiter=";")
        w.writerow(headers)
        w.writerows([[safe_cell(x) for x in row] for row in values])
        return ("\ufeff" + out.getvalue()).encode(), "text/csv; charset=utf-8"
    if format == "xlsx":
        book = Workbook()
        ws = book.active
        ws.title = "Отзывы"
        ws.append(headers)
        for row in values:
            ws.append([safe_cell(x) for x in row])
            for cell in ws[ws.max_row]:
                cell.data_type = "s"
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        out = io.BytesIO()
        book.save(out)
        return (
            out.getvalue(),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    raise ValueError("Неизвестный формат.")
