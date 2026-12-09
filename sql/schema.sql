CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL CHECK(length(trim(text)) BETWEEN 3 AND 3000),
    sentiment TEXT NOT NULL CHECK(sentiment IN ('negative', 'neutral', 'positive')),
    confidence REAL NOT NULL CHECK(confidence BETWEEN 0 AND 1),
    model_version TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_reviews_sentiment ON reviews(sentiment);
