from dataclasses import dataclass
from datetime import date
import json
from ..db import get_db, settings
from .aspects import ASPECTS

LABELS = {
    "negative": "Отрицательная",
    "neutral": "Нейтральная",
    "positive": "Положительная",
}
FILTER_KEYS = {
    "query",
    "from",
    "to",
    "product_id",
    "category",
    "source",
    "tone",
    "aspect",
    "aspect_tone",
    "review_required",
    "mixed",
}


@dataclass
class FilterSpec:
    values: dict

    @classmethod
    def parse(cls, args, extras=()):
        if set(args) - FILTER_KEYS - set(extras):
            raise ValueError("Неизвестный параметр фильтра.")
        v = {k: str(args[k]) for k in FILTER_KEYS if args.get(k) not in (None, "")}
        for k in ["from", "to"]:
            if k in v:
                try:
                    date.fromisoformat(v[k])
                except ValueError:
                    raise ValueError("Неверная дата фильтра.")
        if v.get("from", "") > v.get("to", "9999"):
            raise ValueError("Начало периода позже окончания.")
        for k in ["tone", "aspect_tone"]:
            if k in v and v[k] not in LABELS:
                raise ValueError("Неизвестная тональность.")
        if "aspect" in v and v["aspect"] not in ASPECTS:
            raise ValueError("Неизвестный аспект.")
        if "product_id" in v and (
            not v["product_id"].isdigit() or int(v["product_id"]) < 1
        ):
            raise ValueError("Неверный товар.")
        for k in ["mixed", "review_required"]:
            if k in v and v[k] not in ["0", "1"]:
                raise ValueError("Неверный логический фильтр.")
        if any(len(x) > 300 for x in v.values()):
            raise ValueError("Слишком длинный фильтр.")
        return cls(v)


def all_reviews():
    db = get_db()
    threshold = settings()["threshold"]
    rows = []
    sql = """SELECT r.*,p.name product_name,p.category,pr.payload FROM reviews r LEFT JOIN products p ON p.id=r.product_id LEFT JOIN predictions pr ON pr.id=(SELECT MAX(id) FROM predictions WHERE review_id=r.id) ORDER BY r.id DESC"""
    corrections = {}
    for c in db.execute("SELECT * FROM corrections ORDER BY id"):
        corrections[c["review_id"]] = dict(c)
    for raw in db.execute(sql):
        r = dict(raw)
        pred = json.loads(r.pop("payload") or "{}")
        c = corrections.get(r["id"])
        r["prediction"] = pred
        r["correction"] = c
        r["label"] = c["label"] if c and c["label"] else pred.get("label")
        r["aspects"] = (
            json.loads(c["aspects"]) if c and c["aspects"] else pred.get("aspects", [])
        )
        tones = {a["label"] for a in r["aspects"]}
        r["mixed"] = {"positive", "negative"} <= tones
        r["review_required"] = (
            pred.get("score") is None
            or pred.get("score", 0) < threshold
            or any(a.get("needs_review") for a in r["aspects"])
        ) and not c
        rows.append(r)
    return rows


def filtered(spec, rows=None):
    v = spec.values
    out = []
    for r in all_reviews() if rows is None else rows:
        if (
            v.get("query")
            and v["query"].casefold() not in r["original_text"].casefold()
        ):
            continue
        if any(
            v.get(k) and v[k] != str(r.get(k) or "")
            for k in ["product_id", "category", "source"]
        ):
            continue
        if v.get("tone") and v["tone"] != r["label"]:
            continue
        if v.get("from") and (not r["review_date"] or r["review_date"] < v["from"]):
            continue
        if v.get("to") and (not r["review_date"] or r["review_date"] > v["to"]):
            continue
        if any(k in v and r[k] != (v[k] == "1") for k in ["mixed", "review_required"]):
            continue
        if (v.get("aspect") or v.get("aspect_tone")) and not any(
            (not v.get("aspect") or a["aspect_key"] == v["aspect"])
            and (not v.get("aspect_tone") or a["label"] == v["aspect_tone"])
            for a in r["aspects"]
        ):
            continue
        out.append(r)
    return out


def summary(rows):
    counts = {k: sum(r["label"] == k for r in rows) for k in LABELS}
    n = sum(counts.values())
    dates = {}
    for r in rows:
        if r["review_date"] and r["label"] in LABELS:
            bucket = dates.setdefault(r["review_date"], {k: 0 for k in LABELS})
            bucket[r["label"]] += 1
    return dict(
        total=len(rows),
        classified=n,
        unclassified=len(rows) - n,
        counts=counts,
        shares={k: (v / n if n else None) for k, v in counts.items()},
        mixed=sum(r["mixed"] for r in rows),
        needs_review=sum(r["review_required"] for r in rows),
        missing_dates=sum(not r["review_date"] for r in rows),
        dates=[
            dict(date=d, counts=c, n=sum(c.values())) for d, c in sorted(dates.items())
        ],
    )


def issues(rows, spec):
    states = {
        r["key"]: r["status"] for r in get_db().execute("SELECT * FROM issue_states")
    }
    result = []
    scope = spec.values.get("product_id", "all")
    for key, (name, _) in ASPECTS.items():
        evidence = [
            r
            for r in rows
            if any(
                a["aspect_key"] == key and a["label"] == "negative"
                for a in r["aspects"]
            )
        ]
        if not evidence:
            continue
        issue_key = scope + ":" + key
        result.append(
            dict(
                key=issue_key,
                aspect=key,
                name=name,
                count=len(evidence),
                denominator=len(rows),
                share=len(evidence) / len(rows) if rows else None,
                evidence=evidence,
                status=states.get(issue_key, "Новая"),
                products=list(
                    {
                        r["product_id"]: r["product_name"]
                        for r in evidence
                        if r["product_id"]
                    }.items()
                ),
                repeated=len(evidence) >= 2,
            )
        )
    return sorted(result, key=lambda x: (-x["count"], x["name"]))


ACTIONS = {
    "freshness": "Проверить жалобы на свежесть и запросить данные партии",
    "taste": "Сопоставить отзывы о вкусе с характеристиками продукта",
    "expiry": "Проверить маркировку срока годности по документам партии",
    "composition": "Сверить состав и маркировку с карточкой продукции",
    "quantity": "Проверить контрольные взвешивания и комплектность",
    "packaging": "Проверить целостность упаковки и условия отгрузки",
    "storage": "Запросить фактические данные хранения и перевозки",
    "delivery": "Сверить обещанные и фактические сроки доставки",
    "price": "Сопоставить цену с объёмом и характеристиками продукта",
    "service": "Проверить обработку обращения покупателя",
    **{
        k: "Проверить историческую жалобу: " + v[0].lower()
        for k, v in ASPECTS.items()
        if k
        not in [
            "freshness",
            "taste",
            "expiry",
            "composition",
            "quantity",
            "packaging",
            "storage",
            "delivery",
            "price",
            "service",
        ]
    },
}


def recommendations(items):
    states = {
        r["key"]: dict(r)
        for r in get_db().execute("SELECT * FROM recommendation_states")
    }
    return [
        dict(
            x,
            title=ACTIONS[x["aspect"]]
            if x["repeated"]
            else "Проверить единичную жалобу: " + x["name"].lower(),
            rec_status=states.get(x["key"], {}).get("status", "Новая"),
            checked=json.loads(states.get(x["key"], {}).get("checked", "[]")),
            rule_version="actions-1",
        )
        for x in items
    ]


def products(rows):
    result = []
    for p in get_db().execute("SELECT * FROM products ORDER BY name"):
        rs = [r for r in rows if r["product_id"] == p["id"]]
        if not rs:
            continue
        ratings = [r["rating"] for r in rs if r["rating"] is not None]
        result.append(
            dict(
                p,
                **summary(rs),
                rating_n=len(ratings),
                rating_avg=sum(ratings) / len(ratings) if ratings else None,
            )
        )
    return sorted(result, key=lambda p: -p["counts"]["negative"])
