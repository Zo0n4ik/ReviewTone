import re


def clean_text(text):
    """Одинаковая очистка текста при обучении и при работе сайта."""
    text = text.lower().replace("ё", "е")
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"[^а-яa-z\s]", " ", text)
    text = re.sub(r"\s+", " ", text)
    # Частицы «не» и «ни» сохраняем: они меняют смысл отзыва.
    return text.strip()
