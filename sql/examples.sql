-- Все отзывы. Даты в базе хранятся в UTC.
SELECT id, text, sentiment, confidence, created_at FROM reviews ORDER BY id DESC;

-- Количество отзывов каждого класса.
SELECT sentiment, COUNT(*) AS total FROM reviews GROUP BY sentiment;

-- Динамика по дням.
SELECT date(created_at) AS day, COUNT(*) AS total
FROM reviews GROUP BY date(created_at) ORDER BY day;

-- Фильтр (в Python вместо литерала используется параметр ?).
SELECT * FROM reviews WHERE sentiment = 'negative' ORDER BY id DESC;
