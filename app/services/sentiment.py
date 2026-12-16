import hashlib, json, re
import joblib
from .aspects import analyze


class Sentiment:
    def __init__(self, root):
        self.model = None
        self.report = None
        self.error = None
        try:
            self.report = json.loads(
                (root / "ml/reports/agro/current.json").read_text(encoding="utf-8")
            )
            p = root / "ml/artifacts/agro.joblib"
            if (
                hashlib.sha256(p.read_bytes()).hexdigest()
                != self.report["model_sha256"]
            ):
                raise ValueError("checksum")
            self.model = joblib.load(p)
        except Exception as e:
            self.error = str(type(e).__name__)

    def predict(self, text, threshold=0.55):
        if (
            not isinstance(text, str)
            or not 3 <= len(text) <= 3000
            or not re.search("[а-яА-ЯёЁ]", text)
        ):
            raise ValueError("Нужен русский текст длиной 3–3000 символов.")
        if self.model is None:
            raise RuntimeError("Модель недоступна. Выполните обучение.")
        proba = self.model.predict_proba([text])[0]
        labels = self.model.classes_
        aspects = analyze(text)
        tones = {a["label"] for a in aspects}
        word = self.model.named_steps["features"].transformer_list[0][1]
        tokens = word.build_analyzer()(text)
        known = (
            bool(tokens)
            and sum(t in word.vocabulary_ for t in tokens) / len(tokens) >= 0.1
        )
        return dict(
            label=str(labels[proba.argmax()]) if known else None,
            probabilities=dict(zip(labels, map(float, proba))) if known else None,
            score=float(max(proba)) if known else None,
            review_required=bool(
                not known
                or max(proba) < threshold
                or any(a["needs_review"] for a in aspects)
            ),
            mixed={"positive", "negative"} <= tones,
            aspects=aspects,
            version=self.report["version"],
            domain="food-feedback",
            probability_method="native-uncalibrated",
        )
