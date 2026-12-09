import re


def clean_text(text):
    """Одинаковая очистка текста при обучении и при работе сайта."""
    text = text.lower().replace("ё", "е")
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"[^а-яa-z\s]", " ", text)
    text = re.sub(r"\s+", " ", text)
    # Частицы «не» и «ни» сохраняем: они меняют смысл отзыва.
    return text.strip()


def mark_negation(text):
    """«Не хороший» становится отдельным признаком «не_хороший»."""
    # Так положительное слово после «не» не считается обычной похвалой.
    return re.sub(r"\bне\s+([а-яa-z]+)", r"не_\1", text)
