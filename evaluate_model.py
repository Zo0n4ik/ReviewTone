"""Проверка готовой модели. Не обучает и не изменяет историю сайта."""
import csv
import json

from config import BASE_DIR, METRICS_PATH
from sentiment import load_model
from text_processing import clean_text
from train_model import read_rows, get_split, measure, save_predictions


def evaluate():
    bundle = load_model()
    model = bundle["pipeline"]
    metrics = json.loads(METRICS_PATH.read_text(encoding="utf-8"))
    test = get_split(read_rows(BASE_DIR / "data" / "reviews.csv"), "test")
    checked = measure(model, *test)
    if metrics["version"] != bundle["version"] or checked["confusion_matrix"] != metrics["confusion_matrix"]:
        raise RuntimeError("Результаты test расходятся с metrics.json")
    print("Test:", checked["accuracy"], checked["macro_f1"])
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
        "Выбор варианта: по Macro F1 на validation. Данные test и acceptance в этот критерий не входят. Итоговая конфигурация: `" + metrics["model_type"] + "`.",
        "",
        "## Проверка на реальных отзывах",
        "",
        "Accuracy новой модели на test: **" + str(round(metrics["accuracy"] * 100, 2)) + "%**. Macro F1: " + str(round(metrics["macro_f1"], 4)) + ".",
    ]
    report.extend(["", "|Класс|Precision|Recall|F1|Число|", "|---|---:|---:|---:|---:|"])
    for label in metrics["labels"] + ["macro avg", "weighted avg"]:
        row = checked["report"][label]
        report.append(f"|{label}|{row['precision']:.4f}|{row['recall']:.4f}|{row['f1-score']:.4f}|{int(row['support'])}|")
    report.extend(["", "Матрица ошибок. Строки содержат исходные метки, столбцы показывают прогноз.", "",
                   "|Класс|negative|neutral|positive|","|---|---:|---:|---:|"])
    for label, values in zip(metrics["labels"], checked["confusion_matrix"]):
        report.append("|" + label + "|" + "|".join(map(str, values)) + "|")
    report.append(f"\nТемпература {metrics['temperature']}. Подробности в DIAGNOSTICS.md и IMPROVEMENTS.md.")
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
    report.extend(["", "Полные ответы всех проверок лежат в `data/*_predictions.csv`. Точные метрики — в `model/metrics.json` и `model/evaluation.json`. Повторная проверка: `python evaluate_model.py`.", "", "## Ограничения", "", "Тональность зависит от контекста. Наличие мата само по себе не означает отрицательную оценку. Сарказм, сложные противопоставления и фактические описания без оценки всё ещё могут распознаваться неверно. Температура выбрана по log loss на validation. На других данных уверенность может быть смещена."])
    (BASE_DIR / "docs" / "MODEL_REPORT.md").write_text("\n".join(report) + "\n", encoding="utf-8")


if __name__ == "__main__":
    evaluate()
