import json
import os
import secrets

from flask import Flask, abort, redirect, render_template, request, session, url_for

from config import DATABASE_PATH, LABEL_NAMES, LABELS, METRICS_PATH
from database import get_review, get_reviews, get_statistics, init_database, save_review
from sentiment import analyze_review, has_many_unknown_words, load_model


def create_app(database_path=DATABASE_PATH):
    app = Flask(__name__)
    app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
    app.config["MAX_CONTENT_LENGTH"] = 32 * 1024
    init_database(database_path)
    bundle = load_model()
    metrics = json.loads(METRICS_PATH.read_text(encoding="utf-8"))
    evaluation_path = METRICS_PATH.parent / "evaluation.json"
    evaluation = None
    if evaluation_path.exists():
        candidate = json.loads(evaluation_path.read_text(encoding="utf-8"))
        if candidate["version"] == bundle["version"]:
            evaluation = candidate

    @app.context_processor
    def common_data():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_hex(24)
        return {"label_names": LABEL_NAMES, "labels": LABELS, "csrf_token": session["csrf_token"]}

    @app.route("/", methods=["GET", "POST"])
    def index():
        error = None
        text = ""
        if request.method == "POST":
            if request.form.get("csrf_token") != session.get("csrf_token") or "csrf_token" not in session:
                abort(400, "Обновите страницу и повторите отправку.")
            text = request.form.get("text", "").strip()
            try:
                if not 3 <= len(text) <= 3000:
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
        review = get_review(review_id, database_path)
        if review is None:
            abort(404)
        unknown_words = has_many_unknown_words(review["text"], bundle)
        outdated = review["model_version"] != bundle["version"]
        return render_template("result.html", review=review, unknown_words=unknown_words,
                               outdated=outdated)

    @app.get("/history")
    def history():
        selected = request.args.get("sentiment", "")
        if selected and selected not in LABELS:
            abort(400)
        page = request.args.get("page", 1, type=int)
        page = max(1, min(page, 1000000))
        rows = get_reviews(selected, page, database_path)
        return render_template("history.html", rows=rows, selected=selected, page=page)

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
