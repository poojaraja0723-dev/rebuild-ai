"""Train the material classifier.
Folder layout (add 50+ images per class for decent accuracy):
dataset/brick/*.jpg  dataset/cement/*.jpg  dataset/wood/*.jpg
dataset/steel/*.jpg  dataset/tile/*.jpg    dataset/glass/*.jpg
Run:  python train_model.py
"""
import os, glob, joblib, numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import classification_report
from ai_engine import extract_features, CATEGORIES, MODEL_PATH

X, y = [], []
for c in CATEGORIES:
    files = [f for ext in ("jpg", "jpeg", "png", "webp") for f in glob.glob(f"dataset/{c}/*.{ext}")]
    for f in files:
        try:
            X.append(extract_features(f)); y.append(c)
        except Exception as e:
            print("skip", f, e)
    print(c, len(files), "images")
if len(set(y)) < 2:
    raise SystemExit("Add images to dataset/<category>/ folders first.")
X, y = np.array(X), np.array(y)
Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, stratify=y if min(np.bincount(np.unique(y, return_inverse=True)[1])) > 1 else None, random_state=42)
clf = RandomForestClassifier(n_estimators=300, random_state=42).fit(Xtr, ytr)
print(classification_report(yte, clf.predict(Xte)))
os.makedirs(os.path.dirname(MODEL_PATH), exist_ok=True)
joblib.dump(clf, MODEL_PATH)
print("Saved", MODEL_PATH)
