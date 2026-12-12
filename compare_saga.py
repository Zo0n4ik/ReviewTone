"""Проверка настроек SAGA на неизменных признаках исходного train."""
import numpy as np
from sklearn.metrics import log_loss
from sentiment import load_model
from train_model import DATA_DIR, read_rows, get_split, measure

def run():
    rows = read_rows(DATA_DIR / "reviews.csv")
    texts, labels = get_split(rows, "train")
    validation, expected = get_split(rows, "validation")
    n = len(texts)
    for row in read_rows(DATA_DIR / "colloquial_train.csv"):
        texts.append(row["text"])
        labels.append(row["sentiment"])
    model = load_model()["pipeline"]
    features = model[0]
    X, V = features.transform(texts), features.transform(validation)
    weights = np.ones(len(labels))
    weights[n:] = 3
    width = len(features.transformer_list[0][1].vocabulary_)
    for scale in [1, 1.5, .5]:
        # Второй блок разреженной матрицы содержит символьные признаки.
        for matrix in (X, V):
            matrix.data[matrix.indices >= width] *= scale / features.transformer_weights["characters"]
        features.transformer_weights["characters"] = scale
        for c in [1, .5]:
            clf = model[-1].set_params(solver="saga", C=c, tol=.001)
            clf.fit(X, labels, sample_weight=weights)
            result = measure(clf, V, expected)
            print(scale, c, clf.n_iter_, result["macro_f1"], result["accuracy"],
                  log_loss(expected, clf.predict_proba(V)), flush=True)

if __name__ == "__main__":
    run()
