import sqlite3

from config import BASE_DIR, DATABASE_PATH


def connect_database(path=DATABASE_PATH):
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection


def init_database(path=DATABASE_PATH):
    path.parent.mkdir(parents=True, exist_ok=True)
    schema = (BASE_DIR / "sql" / "schema.sql").read_text(encoding="utf-8")
    connection = connect_database(path)
    try:
        connection.executescript(schema)
        connection.commit()
    finally:
        connection.close()


def save_review(text, sentiment, confidence, version, path=DATABASE_PATH):
    connection = connect_database(path)
    try:
        cursor = connection.execute(
            "INSERT INTO reviews (text, sentiment, confidence, model_version) "
            "VALUES (?, ?, ?, ?)",
            (text, sentiment, confidence, version),
        )
        connection.commit()
        return cursor.lastrowid
    finally:
        connection.close()


def get_review(review_id, path=DATABASE_PATH):
    connection = connect_database(path)
    try:
        return connection.execute("SELECT * FROM reviews WHERE id = ?", (review_id,)).fetchone()
    finally:
        connection.close()


def get_reviews(sentiment="", page=1, path=DATABASE_PATH, search="", *, extra=False):
    connection = connect_database(path)
    query = "SELECT * FROM reviews"
    parameters = []
    if sentiment:
        query += " WHERE sentiment = ?"
        parameters.append(sentiment)
    if search:
        # SQLite lower() без расширений не приводит кириллицу к нижнему регистру.
        connection.create_function("fold", 1, str.casefold)
        query += (" AND " if sentiment else " WHERE ") + "instr(fold(text), ?) > 0"
        parameters.append(search.casefold())
    query += " ORDER BY id DESC LIMIT ? OFFSET ?"
    parameters.append(21 if extra else 20)
    parameters.append((page - 1) * 20)
    try:
        return connection.execute(query, parameters).fetchall()
    finally:
        connection.close()


def get_statistics(path=DATABASE_PATH):
    connection = connect_database(path)
    try:
        counts = connection.execute(
            "SELECT sentiment, COUNT(*) AS total FROM reviews GROUP BY sentiment"
        ).fetchall()
        days = connection.execute(
            "SELECT date(created_at) AS day, COUNT(*) AS total FROM reviews "
            "GROUP BY date(created_at) ORDER BY day DESC LIMIT 14"
        ).fetchall()
        return counts, days
    finally:
        connection.close()
