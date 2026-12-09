import joblib

from config import MODEL_PATH
from text_processing import clean_text


def load_model():
    if not MODEL_PATH.exists():
        raise RuntimeError("Модель не найдена. Сначала выполните: python train_model.py")
    # Загружаем только свою локальную модель, не файлы от посетителей.
    return joblib.load(MODEL_PATH)


def analyze_review(text, bundle):
    cleaned = clean_text(text)
    if len(cleaned) < 3 or not any("а" <= letter <= "я" for letter in cleaned):
        raise ValueError("Введите содержательный отзыв на русском языке.")
    model = bundle["pipeline"]
    # Проверяем знакомые слова, чтобы случайные буквы с общими частями
    # не превращались в осмысленный прогноз символьной модели.
    vector = get_word_vectorizer(bundle).transform([cleaned])
    if vector.nnz == 0:
        raise ValueError("Модель не знает слов этого отзыва. Попробуйте описать покупку подробнее.")
    probabilities = model.predict_proba([cleaned])[0]
    scores = {}
    for label, probability in zip(model.classes_, probabilities):
        scores[label] = float(probability)
    sentiment = max(scores, key=scores.get)
    return sentiment, scores[sentiment]


def get_word_vectorizer(bundle):
    features = bundle["pipeline"].named_steps["tfidf"]
    if hasattr(features, "transformer_list"):
        return dict(features.transformer_list)["words"]
    return features


def has_many_unknown_words(text, bundle):
    """Предупреждаем о незнакомой лексике, не меняя ответ модели вручную."""
    words = clean_text(text).split()
    words = [word for word in words if len(word) >= 2]
    vocabulary = get_word_vectorizer(bundle).vocabulary_
    known_count = 0
    for word in words:
        if word in vocabulary:
            known_count += 1
    return bool(words) and known_count / len(words) < 0.7
