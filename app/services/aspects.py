"""Food feedback topics, conservative local polarity with exact original spans."""

import re
from .aspects_clothing import ASPECTS as LEGACY_ASPECTS

AGRO_ASPECTS = {
    "freshness": ("Свежесть", r"свеж|тухл|плесен|прогоркл|испорчен|гнил"),
    "taste": (
        "Вкус и аромат",
        r"вкус|аромат|запах|горьк|кислин|кислот|солён|солен|слад",
    ),
    "expiry": (
        "Срок годности",
        r"срок|годност|просроч|дат[ауы]\s+(изготов|производ|выпуск)",
    ),
    "composition": (
        "Состав и соответствие",
        r"состав|ингредиент|добавк|натураль|подделк|описан|этикет|маркиров",
    ),
    "quantity": (
        "Вес и комплектность",
        r"недовес|вес|грамм|килограмм|комплект|количеств|не хватает",
    ),
    "packaging": (
        "Упаковка",
        r"упаков|пакет|пачк|бан[коч]|герметич|вакуум|коробк|крышк|протек",
    ),
    "storage": (
        "Хранение и температура",
        r"хран|температур|размороз|заморож|растая|холод|тёпл|тепл",
    ),
    "delivery": ("Доставка", r"достав|посыл|пришл|получил|курьер|привез|привёз"),
    "price": ("Цена", r"цен|деньг|стоим|дорог|дешев|дёшев"),
    "service": ("Обслуживание", r"продав|обслуж|возврат|возмещ|поддержк"),
}
# Legacy keys remain readable for existing history and URLs. New inference uses Agro only.
ASPECTS = {**LEGACY_ASPECTS, **AGRO_ASPECTS}
NEG = r"плох|ужас|невкус|невкусн|не\s+вкус|прогоркл|тухл|плесен|испорчен|гнил|просроч|недовес|порван|поврежд|протек|разбит|помят|вскрыт|разгермет|не\s+понрав|не\s+соответств|не\s+хватает|долг|задерж|горчит|горьк|кислый|обман|подделк|размороз|растая|дорого"
POS = r"отлич|хорош|прият|вкусн|ароматн|свеж|цел[аыя]|герметич|быстр|довол|понрав|рекоменд|качествен|выгод|недорог"


def analyze(text):
    out = []
    boundaries = list(re.finditer(r"[.!?;,]|\b(?:но|зато|однако)\b", text, flags=re.I))
    start = 0
    for end, next_start in [(m.start(), m.end()) for m in boundaries] + [
        (len(text), len(text))
    ]:
        raw = text[start:end]
        fragment = raw.strip()
        offset = start + len(raw) - len(raw.lstrip())
        start = next_start
        if not fragment:
            continue
        low = fragment.casefold()
        clean = re.sub(r"не\s+плох\w*", "хороший", low)
        negative = bool(re.search(NEG, clean)) or bool(
            re.search(r"не\s+(свеж\w*|прият\w*|качествен\w*)", clean)
        )
        positive = bool(re.search(POS, clean)) and not negative
        label = "negative" if negative else "positive" if positive else "neutral"
        for key, (name, pattern) in AGRO_ASPECTS.items():
            if re.search(pattern, low):
                out.append(
                    dict(
                        aspect_key=key,
                        name=name,
                        label=label,
                        evidence=fragment,
                        start=offset,
                        end=offset + len(fragment),
                        method="agro-rules-1",
                        needs_review=True,
                    )
                )
    return out
