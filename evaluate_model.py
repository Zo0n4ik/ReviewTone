"""Проверка готовой модели. Не обучает и не изменяет историю сайта."""
import csv
import json

from config import BASE_DIR, METRICS_PATH
from sentiment import load_model
from text_processing import clean_text
from train_model import measure, save_predictions


def evaluate():
    bundle = load_model()
    model = bundle["pipeline"]
    results = {"version": bundle["version"]}
    for name in ["user_examples", "challenge", "acceptance"]:
        path = BASE_DIR / "data" / (name + ".csv")
        with path.open(encoding="utf-8", newline="") as file:
            rows = list(csv.DictReader(file))
        texts = [clean_text(row["text"]) for row in rows]
        labels = [row["sentiment"] for row in rows]
        predictions = model.predict(texts)
        result = measure(model, texts, labels)
        result["correct"] = sum(expected == predicted for expected, predicted in zip(labels, predictions))
        result["errors"] = []
        for text, expected, predicted in zip(texts, labels, predictions):
            if expected != predicted:
                result["errors"].append({"text": text, "expected": expected, "predicted": str(predicted)})
        results[name] = result
        save_predictions(model, texts, labels, name + "_predictions.csv")
        print(name, str(result["correct"]) + "/" + str(result["size"]), flush=True)
    output = BASE_DIR / "model" / "evaluation.json"
    output.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    metrics = json.loads(METRICS_PATH.read_text(encoding="utf-8"))
    report = [
        "# Проверка улучшенной модели",
        "",
        "Версия: `" + bundle["version"] + "`.",
        "",
        "## Состав обучения",
        "",
        "- Реальных отзывов в train: " + str(metrics["real_train_size"]) + ".",
        "- Авторских синтетических примеров в train: " + str(metrics["synthetic_train_size"]) + ".",
        "- Реальных отзывов в validation: " + str(metrics["validation_size"]) + ".",
        "- Реальных отзывов в test: " + str(metrics["test_size"]) + ".",
        "",
        "Синтетические примеры не выдаются за реальные отзывы. Набор из 42 фраз и 6 фраз пользователя — открытые проверки разработки: их использовали при улучшении модели. Они не являются независимой оценкой качества.",
        "",
        "Выбор варианта: 80% validation macro F1 + 20% accuracy открытого набора разработки. Данные test и acceptance в этот критерий не входят. Символьный вариант сравнивался со словесным; сохранён вариант с лучшим критерием: `" + metrics["model_type"] + "`.",
        "",
        "## Проверка на реальных отзывах",
        "",
        "Accuracy новой модели на test: **" + str(round(metrics["accuracy"] * 100, 2)) + "%**. Macro F1: " + str(round(metrics["macro_f1"], 4)) + ".",
    ]
    if "baseline_same_test" in metrics:
        baseline = metrics["baseline_same_test"]
        report.append("Accuracy старой модели на том же test: **" + str(round(baseline["accuracy"] * 100, 2)) + "%**.")
    report.extend([
        "",
        "Старые 1800 проверочных отзывов остались в test; дополнительные тестовые и валидационные отзывы не входят в старые 9000. Дубликаты нормализованных текстов удалены до разделения. Test не использовался для выбора между кандидатами. При разработке выполнены повторные измерения; это внутренний тест проекта, а не внешний сертифицированный бенчмарк.",
        "",
        "## Дополнительные проверки",
        "",
        "| Набор | Правильно | Назначение |",
        "| --- | ---: | --- |",
    ])
    purposes = {"user_examples": "Известные ошибки со скриншотов", "challenge": "Открытые проверки разработки", "acceptance": "Дополнительные 30 авторских фраз вне обучения и критерия выбора"}
    for name, result in results.items():
        if name == "version":
            continue
        report.append("| " + name + " | " + str(result["correct"]) + "/" + str(result["size"]) + " | " + purposes[name] + " |")
    report.extend(["", "Это небольшие вручную размеченные наборы, а не доказательство такого же качества на любом разговорном отзыве.", "", "## Оставшиеся ошибки acceptance", ""])
    for error in results["acceptance"]["errors"]:
        report.append("- «" + error["text"] + "»: ожидалось `" + error["expected"] + "`, получено `" + error["predicted"] + "`.")
    report.extend(["", "Полные ответы всех проверок лежат в `data/*_predictions.csv`. Точные метрики — в `model/metrics.json` и `model/evaluation.json`. Повторная проверка: `python evaluate_model.py`.", "", "## Ограничения", "", "Тональность зависит от контекста. Наличие мата само по себе не означает отрицательную оценку. Сарказм, сложные противопоставления и фактические описания без оценки всё ещё могут распознаваться неверно. Оценки уверенности не проходили отдельную калибровку."])
    (BASE_DIR / "docs" / "MODEL_REPORT.md").write_text("\n".join(report) + "\n", encoding="utf-8")


if __name__ == "__main__":
    evaluate()
