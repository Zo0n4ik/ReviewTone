"""Проверки сайта на временной базе: личная история не меняется."""
import csv
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from app import create_app
from config import BASE_DIR, LABELS, METRICS_PATH
from database import get_reviews, get_statistics
from sentiment import analyze_review, has_many_unknown_words, load_model
from text_processing import clean_text
from train_model import load_dataset, read_rows


class ProjectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle = load_model()

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.database = Path(self.directory.name) / "test.sqlite3"
        self.app = create_app(self.database)
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()
        self.client.get("/")
        with self.client.session_transaction() as session:
            self.token = session["csrf_token"]

    def tearDown(self):
        self.directory.cleanup()

    def submit(self, text):
        return self.client.post("/", data={"text": text, "csrf_token": self.token})


    def test_exact_page_and_literal_search(self):
        from database import save_review
        for i in range(20):
            save_review("Скидка 10% " + str(i), "neutral", .5, "old", self.database)
        self.assertNotIn("Следующая", self.client.get("/history").get_data(as_text=True))
        save_review("Платье красное", "positive", .8, "old", self.database)
        self.assertIn("Следующая", self.client.get("/history").get_data(as_text=True))
        self.assertEqual(len(get_reviews(path=self.database, search="ПЛАТЬЕ")), 1)
        self.assertFalse(get_reviews(path=self.database, search="%' OR 1=1--"))
        self.assertEqual(len(get_reviews(path=self.database, search="%")), 20)

    def test_unavailable_model_keeps_history(self):
        from unittest.mock import patch
        with patch("app.load_model", side_effect=RuntimeError("Файл повреждён")):
            with self.assertLogs("app", level="ERROR"):
                client = create_app(self.database).test_client()
            self.assertEqual(client.get("/").status_code, 503)
            self.assertEqual(client.get("/history").status_code, 200)
            self.assertEqual(client.get("/model").status_code, 503)

    def test_checksum_before_deserialization(self):
        from unittest.mock import patch
        path = self.database.with_name("fake.joblib")
        path.write_bytes(b"bad")
        path.with_suffix(".sha256").write_text("wrong")
        with patch("sentiment.MODEL_PATH", path), patch("sentiment.joblib.load") as loader:
            with self.assertRaises(RuntimeError):
                load_model()
            loader.assert_not_called()

    def test_distribution_and_bounds(self):
        from sentiment import class_scores
        scores = class_scores("Отличный товар", self.bundle)
        self.assertAlmostEqual(sum(scores.values()), 1)
        self.assertEqual(set(scores), set(LABELS))
        self.assertEqual(self.client.get("/result/" + "9"*30).status_code, 404)
        for value in ["да", "Платье\0отличное"]:
            self.assertIn('role="alert"', self.submit(value).get_data(as_text=True))
        self.assertFalse(get_reviews(path=self.database))

    def test_acceptance_excluded(self):
        texts = {clean_text(r["text"]) for r in read_rows(BASE_DIR/"data"/"acceptance.csv")}
        for name in ["reviews.csv", "colloquial_train.csv"]:
            self.assertFalse(texts.intersection(load_dataset(BASE_DIR/"data"/name)[0]))

    def test_all_pages_and_empty_database(self):
        for path in ["/", "/history", "/statistics", "/model", "/static/style.css"]:
            with self.subTest(path=path):
                with self.client.get(path) as response:
                    self.assertEqual(response.status_code, 200)
        self.assertEqual(get_statistics(self.database)[0], [])

    def test_analysis_is_saved_and_refresh_does_not_duplicate(self):
        response = self.submit("Отличное платье, ткань приятная, очень довольна покупкой!")
        self.assertEqual(response.status_code, 302)
        for _ in range(2):
            self.assertEqual(self.client.get(response.location).status_code, 200)
        rows = get_reviews(path=self.database)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["sentiment"], "positive")
        self.assertTrue(0 <= rows[0]["confidence"] <= 1)

    def test_invalid_inputs_are_not_saved(self):
        for text in ["", "  ", "!!!", "hello world", "а" * 3001, "щщщщщщщщщщ"]:
            with self.subTest(text=text[:20]):
                response = self.submit(text)
                self.assertEqual(response.status_code, 200)
                self.assertIn('role="alert"', response.get_data(as_text=True))
        self.assertEqual(len(get_reviews(path=self.database)), 0)

    def test_csrf_required(self):
        self.assertEqual(self.client.post("/", data={"text": "Хорошее платье"}).status_code, 400)
        self.assertEqual(len(get_reviews(path=self.database)), 0)

    def test_saved_html_is_escaped(self):
        response = self.submit("Хорошее платье <script>alert('test')</script>")
        html = self.client.get(response.location).get_data(as_text=True)
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_filter_and_statistics(self):
        self.submit("Отличное платье, очень довольна!")
        self.submit("Ужасное качество, ткань плохая, швы кривые.")
        counts, days = get_statistics(self.database)
        self.assertEqual(sum(row["total"] for row in counts), 2)
        self.assertEqual(days[0]["total"], 2)
        self.assertEqual(self.client.get("/history?sentiment=negative").status_code, 200)
        self.assertEqual(self.client.get("/history?sentiment=' OR 1=1--").status_code, 400)

    def test_missing_pages_and_request_limit(self):
        self.assertEqual(self.client.get("/result/999").status_code, 404)
        self.assertEqual(self.client.get("/missing").status_code, 404)
        self.assertEqual(self.client.post("/", data={"text": "x" * 40000}).status_code, 413)
        self.assertEqual(self.client.get("/history?page=-1").status_code, 200)

    def test_sql_constraints(self):
        connection = sqlite3.connect(self.database)
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "INSERT INTO reviews (text, sentiment, confidence, model_version) VALUES (?, ?, ?, ?)",
                    ("Отзыв", "wrong", 2.0, "test"),
                )
        finally:
            connection.close()

    def test_model_and_data_consistency(self):
        texts, labels = load_dataset(BASE_DIR / "data" / "reviews.csv")
        metrics = json.loads(METRICS_PATH.read_text(encoding="utf-8"))
        metadata = json.loads((BASE_DIR / "data" / "metadata.json").read_text(encoding="utf-8"))
        self.assertEqual(len(texts), metadata["rows"])
        self.assertEqual(set(labels), set(LABELS))
        self.assertEqual(metrics["real_train_size"] + metrics["validation_size"] + metrics["test_size"], len(texts))
        self.assertEqual(metrics["real_train_size"] + metrics["synthetic_train_size"], metrics["train_size"])
        self.assertEqual(metrics["version"], self.bundle["version"])
        self.assertEqual(len(set(texts)), len(texts))
        with (BASE_DIR / "data" / "test_predictions.csv").open(encoding="utf-8") as file:
            predictions = list(csv.DictReader(file))
        correct = sum(row["expected"] == row["predicted"] for row in predictions)
        self.assertAlmostEqual(correct / len(predictions), metrics["accuracy"])

    def test_negation_is_preserved_and_three_classes_available(self):
        self.assertEqual(clean_text("НЕ подошёл! Ёлка https://example.com"), "не подошел елка")
        self.assertEqual(set(self.bundle["pipeline"].classes_), set(LABELS))
        for text in ["Платье замечательное", "Качество ужасное", "Заказ пришел, размер средний"]:
            label, confidence = analyze_review(text, self.bundle)
            self.assertIn(label, LABELS)
            self.assertTrue(0 <= confidence <= 1)

    def test_unknown_vocabulary_warning(self):
        text = "Платье фывапролд"
        self.assertTrue(has_many_unknown_words(text, self.bundle))
        response = self.submit(text)
        html = self.client.get(response.location).get_data(as_text=True)
        self.assertIn("много незнакомых модели слов", html)

    def test_user_examples_are_correct(self):
        with (BASE_DIR / "data" / "user_examples.csv").open(encoding="utf-8") as file:
            examples = list(csv.DictReader(file))
        for row in examples:
            with self.subTest(text=row["text"]):
                result, confidence = analyze_review(row["text"], self.bundle)
                self.assertEqual(result, row["sentiment"])

    def test_training_and_evaluation_do_not_overlap(self):
        rows = read_rows(BASE_DIR / "data" / "reviews.csv")
        parts = {"train": set(), "validation": set(), "test": set()}
        for row in rows:
            parts[row["split"]].add(clean_text(row["text"]))
        self.assertFalse(parts["train"] & parts["test"])
        self.assertFalse(parts["train"] & parts["validation"])
        self.assertFalse(parts["test"] & parts["validation"])
        with (BASE_DIR / "data" / "colloquial_train.csv").open(encoding="utf-8") as file:
            synthetic = {clean_text(row["text"]) for row in csv.DictReader(file)}
        self.assertFalse(synthetic & (parts["train"] | parts["validation"] | parts["test"]))
        for name in ["challenge.csv", "user_examples.csv", "acceptance.csv"]:
            with (BASE_DIR / "data" / name).open(encoding="utf-8") as file:
                checks = {clean_text(row["text"]) for row in csv.DictReader(file)}
            self.assertFalse(checks & synthetic)
            self.assertFalse(checks & parts["train"])
        with (BASE_DIR / "data" / "baseline_test_predictions.csv").open(encoding="utf-8") as file:
            old_test = {row["text"] for row in csv.DictReader(file)}
        self.assertTrue(old_test <= parts["test"])

    def test_quality_does_not_regress(self):
        metrics = json.loads(METRICS_PATH.read_text(encoding="utf-8"))
        self.assertGreater(metrics["accuracy"], 0.74)
        with (BASE_DIR / "data" / "acceptance.csv").open(encoding="utf-8") as file:
            examples = list(csv.DictReader(file))
        correct = 0
        for row in examples:
            label, confidence = analyze_review(row["text"], self.bundle)
            if label == row["sentiment"]:
                correct += 1
        self.assertGreaterEqual(correct, 26)

    def test_old_result_can_be_checked_again(self):
        connection = sqlite3.connect(self.database)
        try:
            connection.execute(
                "INSERT INTO reviews (text, sentiment, confidence, model_version) VALUES (?, ?, ?, ?)",
                ("Платье хуйня", "positive", 0.65, "old-version"),
            )
            connection.commit()
        finally:
            connection.close()
        response = self.client.get("/result/1")
        self.assertIn("Проверить новой моделью", response.get_data(as_text=True))
        response = self.submit("Платье хуйня")
        self.assertEqual(response.status_code, 302)
        rows = get_reviews(path=self.database)
        self.assertEqual(rows[0]["sentiment"], "negative")
        self.assertEqual(rows[1]["model_version"], "old-version")


if __name__ == "__main__":
    unittest.main()
