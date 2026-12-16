"""Transparent fragment-level dictionary baseline; never supervised ABSA."""

import re

ASPECTS = {
    "size": ("Размер", r"размер|маломер|большемер"),
    "fit": ("Посадка", r"посадк|сидит|рукав"),
    "material": ("Материал", r"ткан|материал|синтетик|хлопок|катышк|качеств"),
    "sewing": ("Пошив", r"шов|швы|пошив|нитк"),
    "color": ("Цвет", r"цвет|окраск|линя"),
    "appearance": ("Внешний вид", r"выгляд|красив|внешн"),
    "comfort": ("Комфорт", r"удоб|колет|колюч|тепл|тёпл"),
    "price": ("Цена", r"цен|деньг|стоим"),
    "packaging": ("Упаковка", r"упаков|пакет"),
    "description": ("Описание", r"описан|фото|картинк"),
    "delivery": ("Доставка", r"достав|посыл|пришл|получил"),
    "service": ("Обслуживание", r"продав|обслуж|возврат"),
    "defects": ("Дефекты", r"брак|дыр|молни|слом|дефект"),
}
NEG = r"плох|ужас|заеда|слом|дыр|брак|маленьк|маломер|не подош|не соответств|коротк|просвеч|катыш|скатыва|разош|колет|колетс|помят|долг|линя|неприят|не удоб|неудоб|не качеств|некачеств"
POS = r"отлич|хорош|прият|мягк|красив|идеаль|аккурат|быстр|подош|целая|удоб|качествен|размер в размер"


def analyze(text):
    out = []
    for m in re.finditer(r"(?:(?!\bно\b|\bзато\b)[^.!?;,])+", text):
        raw = m.group()
        fragment = raw.strip()
        start = m.start() + len(raw) - len(raw.lstrip())
        low = fragment.casefold()
        if not fragment:
            continue
        clean = re.sub(r"не\s+(плох\w*|ужас\w*)", "хороший", low)
        negative = bool(re.search(NEG, clean)) or bool(
            re.search(r"не\s+(прият\w*|красив\w*|удоб\w*|подош\w*)", clean)
        )
        positive = bool(re.search(POS, clean)) and not negative
        label = "negative" if negative else "positive" if positive else "neutral"
        for key, (name, pattern) in ASPECTS.items():
            if re.search(pattern, low):
                out.append(
                    dict(
                        aspect_key=key,
                        name=name,
                        label=label,
                        evidence=fragment,
                        start=start,
                        end=start + len(fragment),
                        method="rules-1",
                        needs_review=not (negative or positive),
                    )
                )
    return out
