"""Сравнение на validation. Тестовые тексты не участвуют в выборе."""
import json
import numpy as np
from sklearn.svm import LinearSVC
from sklearn.linear_model import LogisticRegression
from sklearn.naive_bayes import MultinomialNB, ComplementNB
from sklearn.metrics import log_loss
from train_model import DATA_DIR, read_rows, create_model, get_split, measure

def run():
    rows = read_rows(DATA_DIR / 'reviews.csv')
    x, y = get_split(rows, 'train')
    v, target = get_split(rows, 'validation')
    n = len(y)
    for row in read_rows(DATA_DIR / 'colloquial_train.csv'):
        x.append(row['text'])
        y.append(row['sentiment'])
    results = {}
    def check(name, clf, weight=3):
        w = np.ones(len(y))
        w[n:] = weight
        clf.fit(X, y, sample_weight=w)
        result = measure(clf, V, target)
        if hasattr(clf, 'predict_proba'):
            p = clf.predict_proba(V)
            result['log_loss'] = log_loss(target, p)
            result['mean_confidence'] = p.max(axis=1).mean()
        results[name] = result
        print(name, result['accuracy'], result['macro_f1'], result.get('log_loss'), flush=True)
        (DATA_DIR.parent/'docs'/'validation.json').write_text(json.dumps(results, indent=2))
    features = create_model(True)[0]
    X = features.fit_transform(x)
    V = features.transform(v)
    width = len(features.transformer_list[0][1].vocabulary_)
    check('MNB', MultinomialNB(alpha=.1))
    check('CNB', ComplementNB(alpha=.1))
    check('SVM', LinearSVC(C=.5, dual=True, random_state=42))
    for scale in [.5, 1., 1.5]:
        X.data[X.indices >= width] *= scale/features.transformer_weights['characters']
        V.data[V.indices >= width] *= scale/features.transformer_weights['characters']
        features.transformer_weights['characters'] = scale
        for c, weight, balanced in [(3,3,None),(1,3,None),(1,1,'balanced')]:
            check(f'LR char={scale} C={c} synth={weight} classes={balanced}',
                  LogisticRegression(solver="lbfgs", C=c, class_weight=balanced, max_iter=500,random_state=42),weight)
    words = create_model(False)[0]
    for k in [1,2]:
        words.set_params(ngram_range=(1,k))
        X = words.fit_transform(x)
        V = words.transform(v)
        check(f'words 1-{k}', LogisticRegression(C=3,max_iter=500))
if __name__ == '__main__':
    run()
