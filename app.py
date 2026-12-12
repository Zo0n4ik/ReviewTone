import json
import os
import sqlite3
import secrets

from flask import Flask, abort, redirect, render_template, request, session, url_for

from config import DATABASE_PATH, LABEL_NAMES, LABELS, METRICS_PATH
from database import get_review, get_reviews, get_statistics, init_database, save_review
from sentiment import class_scores, analyze_review, has_many_unknown_words, load_model


def create_app(database_path=DATABASE_PATH):
    app = Flask(__name__)
    app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
    app.config["MAX_CONTENT_LENGTH"] = 32 * 1024
    init_database(database_path)
    bundle = metrics = evaluation = None
    try:
        bundle = load_model()
        metrics = json.loads(METRICS_PATH.read_text(encoding="utf-8"))
        if metrics["version"] != bundle["version"]:
            metrics = None
        candidate = json.loads((METRICS_PATH.parent / "evaluation.json").read_text(encoding="utf-8"))
        if candidate["version"] == bundle["version"]:
            evaluation = candidate
    except (RuntimeError, OSError, ValueError, KeyError, TypeError):
        app.logger.exception("Ошибка чтения модели или отчёта")

    def unavailable():
        return render_template("error.html", title="Анализ временно недоступен",
                               message="Восстановите папку model и перезапустите сайт. История доступна."), 503

    @app.errorhandler(sqlite3.Error)
    def database_error(error):
        app.logger.error("Ошибка базы данных: %s", error)
        return render_template("error.html", title="База недоступна",
                               message="Проверьте доступ к файлу SQLite и повторите попытку."), 503

    @app.context_processor
    def common_data():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_hex(24)
        return {"label_names": LABEL_NAMES, "labels": LABELS, "csrf_token": session["csrf_token"]}

    @app.route("/", methods=["GET", "POST"])
    def index():
        if bundle is None:
            return unavailable()
        error = None
        text = ""
        if request.method == "POST":
            if request.form.get("csrf_token") != session.get("csrf_token") or "csrf_token" not in session:
                abort(400, "Обновите страницу и повторите отправку.")
            text = request.form.get("text", "").strip()
            try:
                if "\x00" in text or not 3 <= len(text) <= 3000:
                    raise ValueError("Длина отзыва должна быть от 3 до 3000 символов.")
                sentiment, confidence = analyze_review(text, bundle)
                review_id = save_review(text, sentiment, confidence, bundle["version"], database_path)
                # Перенаправление исключает повторную запись при обновлении страницы.
                return redirect(url_for("result", review_id=review_id))
            except ValueError as exception:
                error = str(exception)
        return render_template("index.html", error=error, text=text)

    @app.get("/result/<int:review_id>")
    def result(review_id):
        if review_id > 2**63 - 1:
            abort(404)
        review = get_review(review_id, database_path)
        if review is None:
            abort(404)
        unknown_words = bundle and has_many_unknown_words(review["text"], bundle)
        outdated = bundle and review["model_version"] != bundle["version"]
        return render_template("result.html", review=review, unknown_words=unknown_words,
                               outdated=outdated, scores=class_scores(review["text"], bundle) if bundle and not outdated else None)

    @app.get("/history")
    def history():
        selected = request.args.get("sentiment", "")
        if selected and selected not in LABELS:
            abort(400)
        page = request.args.get("page", 1, type=int)
        page = max(1, min(page, 1000000))
        search = request.args.get("q", "").strip()[:150]
        rows = get_reviews(selected, page, database_path, search, extra=True)
        return render_template("history.html", rows=rows[:20], more=len(rows)>20, search=search, selected=selected, page=page)

    @app.get("/statistics")
    def statistics():
        counts, days = get_statistics(database_path)
        totals = dict.fromkeys(LABELS, 0)
        for row in counts:
            totals[row["sentiment"]] = row["total"]
        total = sum(totals.values())
        return render_template("statistics.html", totals=totals, total=total, days=days)

    @app.get("/model")
    def model_info():
        if not metrics:
            return unavailable()
        return render_template("model.html", metrics=metrics, evaluation=evaluation)

    @app.errorhandler(400)
    def bad_request(error):
        return render_template("error.html", title="Не удалось обработать запрос",
                               message="Обновите страницу и проверьте введённые данные."), 400

    @app.errorhandler(404)
    def not_found(error):
        return render_template("error.html", title="Страница не найдена",
                               message="Такого отзыва или страницы пока нет."), 404

    @app.errorhandler(413)
    def too_large(error):
        return render_template("error.html", title="Слишком большой запрос",
                               message="Введите один отзыв длиной до 3000 символов."), 413

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000, debug=False)
