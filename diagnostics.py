"""Анализ ошибок и уверенности. Данные не добавляются в обучение."""
import json
import re
import numpy as np
from sklearn.metrics import log_loss
from train_model import read_rows, get_split, DATA_DIR, clean_text
from sentiment import load_model, class_scores
from config import BASE_DIR

def run():
    model = load_model()
    pipe = model["pipeline"]
    rows = read_rows(DATA_DIR / "reviews.csv")
    v, y = get_split(rows, "validation")
    p = pipe.predict_proba(v)
    lines = ["# Уверенность на validation", "", "|Интервал|Число|Средний максимум|Доля верных|",
             "|---|---:|---:|---:|"]
    c = p.max(axis=1)
    correct = pipe.classes_[p.argmax(axis=1)] == y
    for a,b in [(0,.45),(.45,.55),(.55,.7),(.7,.85),(.85,1.01)]:
        mask = (c>=a)&(c<b)
        if mask.any():
            lines.append(f"|{a}–{min(b,1)}|{mask.sum()}|{c[mask].mean():.3f}|{correct[mask].mean():.3f}|")
    lines += ["", "## Пробные преобразования при вводе", "",
              "Без переобучения. Сравнение на тех же 6000 отзывах.", ""]
    raw = [r["text"] for r in rows if r["split"]=="validation"]
    for name, texts in [
        ("Штатный вариант",v),
        ("Сжать повторы букв от трёх до одной", [re.sub(r"(.)\1{2,}",r"\1",x) for x in v]),
        ("Убрать частицы не и ни",[re.sub(r"\b(?:не|ни)\b","",x) for x in v]),
        ("Оставить цифры и пунктуацию", [x.lower().replace("ё","е") for x in raw])]:
        lines.append(f"- {name} — {pipe.score(texts,y):.4f} Accuracy.")
    lines += ["", "## Авторские пробы без эталонной метки", "", "|Текст|Прогноз|Оценка|", "|---|---|---:|"]
    examples = """Думал, будет плохо, а оказалось прекрасно
Вроде нормально, но второй раз не куплю
Не могу сказать, что товар плохой
Ну просто великолепно, сломался через пять минут
Обычная вещь, ничего особенного
На ярлыке написано сделано в Китае
Посылку забрала мама, я ещё не видел
Цена высокая, зато качество отличное
Класс
Материал ваще огонь
Качество просто хреновое
Куртка отлчиная
Не понравилось
Блин, да это же охуенно!
Супер!!!
😍😍😍
Платье 😡
Платье 😍
Наушники фонят, звук ужасный
Крем впитался быстро
Оценка 1 из 5
цццщщщфывыв
Как мило, опять прислали чужой размер""".splitlines()
    examples.append("Ждала заказ долго, но ткань мне понравилась. " * 40 + "Возвращать не буду.")
    for x in examples:
        try:
            scores = class_scores(x,model)
            lines.append(f"|{x[:85]}{'… (40 повторов и заключение)' if len(x)>90 else ''}|{max(scores,key=scores.get)}|{max(scores.values()):.1%}|")
        except ValueError:
            lines.append(f"|{x}|Отказ от прогноза|—|")
    (BASE_DIR/"docs"/"DIAGNOSTICS.md").write_text("\n".join(lines),encoding="utf-8")
if __name__ == "__main__":
    run()
