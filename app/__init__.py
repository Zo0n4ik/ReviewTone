import os, secrets
from pathlib import Path
from flask import Flask, g, request, session, jsonify, render_template
from werkzeug.exceptions import HTTPException
from .db import init_db, settings
from .services.sentiment import Sentiment


def create_app(config=None):
    root = Path(__file__).resolve().parents[1]
    instance = root / "instance"
    instance.mkdir(exist_ok=True)
    secret = instance / "secret.key"
    if not secret.exists():
        try:
            fd = os.open(secret, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(secrets.token_hex(32))
        except FileExistsError:
            pass
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=secret.read_text(encoding="utf-8"),
        DATABASE=str(instance / "reviewtone.db"),
        BACKUP_DIR=instance / "backups",
        ROOT=root,
        MAX_CONTENT_LENGTH=11 * 1024 * 1024,
        MAX_FORM_PARTS=60,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        TRUSTED_HOSTS=["127.0.0.1", "localhost", "[::1]"],
    )
    if config:
        app.config.update(config)
    init_db(app.config["DATABASE"])
    app.extensions["sentiment"] = Sentiment(root)

    @app.before_request
    def csrf():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        if request.method not in ["GET", "HEAD", "OPTIONS"]:
            token = request.headers.get("X-CSRF-Token") or request.form.get("csrf", "")
            if not secrets.compare_digest(str(token), session["csrf"]):
                return jsonify(
                    error="Проверка безопасности не пройдена. Обновите страницу."
                ), 400

    @app.after_request
    def headers(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.teardown_appcontext
    def close(error):
        if (db := g.pop("db", None)) is not None:
            db.close()

    @app.context_processor
    def context():
        from .services.analytics import LABELS
        from .services.aspects import ASPECTS

        return dict(
            model_available=app.extensions["sentiment"].model is not None,
            settings=settings(),
            csrf=session.get("csrf"),
            labels=LABELS,
            aspect_names={k: v[0] for k, v in ASPECTS.items()},
            model=app.extensions["sentiment"].report,
        )

    @app.template_filter("pct")
    def pct(v):
        return "—" if v is None else f"{v * 100:.1f}%"

    @app.errorhandler(Exception)
    def error(e):
        if isinstance(e, HTTPException):
            code = e.code
            message = {
                404: "Страница не найдена.",
                413: "Файл превышает лимит загрузки.",
            }.get(code, e.description)
        elif isinstance(e, ValueError):
            code = 422
            message = str(e)
        elif isinstance(e, LookupError):
            code = 404
            message = str(e)
        elif isinstance(e, RuntimeError):
            code = 503
            message = str(e)
        else:
            code = 500
            message = "Не удалось выполнить операцию. Данные не изменены."
            app.logger.error("Request failed: %s", type(e).__name__)
        if request.path.startswith("/api/") or code == 400:
            return jsonify(error=message), code
        return render_template(
            "error.html", title="Ошибка", message=message, code=code
        ), code

    from .routes import bp

    app.register_blueprint(bp)
    return app
