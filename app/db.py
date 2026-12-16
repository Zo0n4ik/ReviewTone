import sqlite3, json
from flask import g, current_app

SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_versions(version INTEGER PRIMARY KEY);
INSERT OR IGNORE INTO schema_versions VALUES(1);
CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY,name TEXT NOT NULL,category TEXT,source TEXT,external_id TEXT,UNIQUE(source,external_id));
CREATE TABLE IF NOT EXISTS imports(id TEXT PRIMARY KEY,filename TEXT,content_hash TEXT,status TEXT,mapping TEXT,rows_json TEXT,results_json TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS reviews(id INTEGER PRIMARY KEY,original_text TEXT NOT NULL,product_id INTEGER REFERENCES products(id),review_date TEXT,rating INTEGER,source TEXT,import_id TEXT REFERENCES imports(id),source_row INTEGER,fingerprint TEXT NOT NULL,ingested_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS review_date_idx ON reviews(review_date);
CREATE INDEX IF NOT EXISTS review_product_idx ON reviews(product_id);
CREATE INDEX IF NOT EXISTS review_fingerprint_idx ON reviews(fingerprint);
CREATE TABLE IF NOT EXISTS predictions(id INTEGER PRIMARY KEY,review_id INTEGER REFERENCES reviews(id) ON DELETE CASCADE,payload TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS corrections(id INTEGER PRIMARY KEY,review_id INTEGER REFERENCES reviews(id) ON DELETE CASCADE,label TEXT,aspects TEXT,reason TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS prediction_review_idx ON predictions(review_id,id);
CREATE INDEX IF NOT EXISTS correction_review_idx ON corrections(review_id,id);
CREATE INDEX IF NOT EXISTS review_import_idx ON reviews(import_id);
CREATE INDEX IF NOT EXISTS review_source_idx ON reviews(source);
CREATE TABLE IF NOT EXISTS issue_states(key TEXT PRIMARY KEY,status TEXT NOT NULL,updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS recommendation_states(key TEXT PRIMARY KEY,status TEXT NOT NULL,checked TEXT DEFAULT '[]');
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
"""


def connect(path):
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def get_db():
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE"])
    return g.db


def init_db(path):
    db = connect(path)
    tables = {
        r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    if (
        "schema_versions" in tables
        and db.execute("SELECT MAX(version) FROM schema_versions").fetchone()[0] != 1
    ):
        raise RuntimeError("Неподдерживаемая версия базы данных.")
    if "review" in tables and "schema_versions" not in tables:
        raise RuntimeError(
            "Обнаружена база v1. Нужна отдельная миграция с резервной копией."
        )
    db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA + "\nCOMMIT;")
    for k, v in {
        "name": "Магазин одежды",
        "threshold": 0.55,
        "duplicate_policy": "skip",
    }.items():
        db.execute("INSERT OR IGNORE INTO settings VALUES(?,?)", (k, json.dumps(v)))
    db.commit()
    db.close()


def settings():
    return {
        r["key"]: json.loads(r["value"])
        for r in get_db().execute("SELECT * FROM settings")
    }
