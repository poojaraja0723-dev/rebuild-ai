"""AI module: image-based material identification (OpenCV + scikit-learn)
and smart matching (TF-IDF + weighted scoring)."""
import os, math
import cv2
import numpy as np

CATEGORIES = ["brick", "cement", "wood", "steel", "tile", "glass"]
MODEL_PATH = os.path.join(os.path.dirname(__file__), "model", "material_model.joblib")
_model = None

def extract_features(path):
    img = cv2.imread(path)
    if img is None:
        raise ValueError("Cannot read image")
    img = cv2.resize(img, (160, 160))
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1, 2], None, [8, 4, 4], [0, 180, 0, 256, 0, 256])
    hist = cv2.normalize(hist, hist).flatten()
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 80, 160)
    lap = cv2.Laplacian(gray, cv2.CV_64F).var()
    extra = [edges.mean() / 255.0, min(lap, 2000) / 2000.0,
             gray.mean() / 255.0, gray.std() / 128.0,
             hsv[..., 1].mean() / 255.0, hsv[..., 0].mean() / 180.0]
    return np.concatenate([hist, extra])

def _load():
    global _model
    if _model is None and os.path.exists(MODEL_PATH):
        import joblib
        _model = joblib.load(MODEL_PATH)
    return _model

def _heuristic(path):
    """Fallback rule-based guess used when no trained model exists yet."""
    f = extract_features(path)
    edge, lap, bright, spread, sat, hue = f[-6:]
    s = {c: 0.1 for c in CATEGORIES}
    if sat < 0.15 and bright > 0.6: s["cement"] += 0.5; s["glass"] += 0.2
    if sat < 0.2 and edge > 0.08: s["steel"] += 0.5
    if sat < 0.2: s["steel"] += 0.2; s["cement"] += 0.2
    if 0.0 <= hue < 0.09 and sat > 0.35: s["brick"] += 0.6
    if 0.04 <= hue < 0.12 and 0.2 < sat <= 0.5: s["wood"] += 0.5
    if edge > 0.12 and bright > 0.5: s["tile"] += 0.4
    if bright > 0.7 and spread < 0.3: s["glass"] += 0.3
    tot = sum(s.values())
    probs = {k: v / tot for k, v in s.items()}
    best = max(probs, key=probs.get)
    return best, probs[best], probs

def identify(path):
    m = _load()
    try:
        if m is None:
            label, conf, probs = _heuristic(path)
            return {"label": label, "confidence": round(conf, 2), "model": "heuristic (train a model for better accuracy)", "probs": probs}
        f = extract_features(path).reshape(1, -1)
        p = m.predict_proba(f)[0]
        probs = {c: float(x) for c, x in zip(m.classes_, p)}
        best = max(probs, key=probs.get)
        return {"label": best, "confidence": round(probs[best], 2), "model": "RandomForest", "probs": probs}
    except Exception as e:
        return {"label": "unknown", "confidence": 0, "model": "error: %s" % e, "probs": {}}

# ---------------- Smart matching ----------------
def haversine(lat1, lng1, lat2, lng2):
    if None in (lat1, lng1, lat2, lng2):
        return None
    R = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))

COND = {"new": 1.0, "good": 0.8, "fair": 0.55, "used": 0.35}

def match_materials(need, materials):
    """Return materials ranked by suitability score (0-100) for a Need."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity
    if not materials:
        return []
    docs = [" ".join(filter(None, [m.name, m.category, m.description or ""])) for m in materials]
    query = " ".join(filter(None, [need.category, need.keywords or ""]))
    try:
        vec = TfidfVectorizer(stop_words="english").fit(docs + [query])
        sims = cosine_similarity(vec.transform([query]), vec.transform(docs))[0]
    except ValueError:
        sims = [0] * len(materials)
    out = []
    for m, sim in zip(materials, sims):
        cat = 1.0 if m.category == need.category else 0.0
        if cat == 0 and sim < 0.2:
            continue
        qty = min(m.quantity / need.quantity, 1.0) if need.quantity else 1.0
        d = haversine(need.lat, need.lng, m.lat, m.lng)
        dist = math.exp(-d / 25.0) if d is not None else 0.5
        want = COND.get(need.condition, 0.55)
        cond = 1.0 if COND.get(m.condition, 0.5) >= want else COND.get(m.condition, 0.5) / want
        score = 0.35 * cat + 0.20 * float(sim) + 0.20 * qty + 0.15 * dist + 0.10 * cond
        out.append({"material": m, "score": round(score * 100, 1),
                    "distance": round(d, 1) if d is not None else None})
    out.sort(key=lambda x: x["score"], reverse=True)
    return out
