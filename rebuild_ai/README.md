# ReBuild AI

Intelligent Construction Material Recovery & Matching Platform (Flask + MySQL + OpenCV + scikit-learn).

## Run
1. Create MySQL database: `CREATE DATABASE rebuild_ai;`
2. Edit `config.py` (MySQL user/password, optional Google Maps key).
3. In the project folder:
```
python -m venv venv
venv\Scripts\activate      (Mac/Linux: source venv/bin/activate)
pip install -r requirements.txt
python app.py
```
4. Open http://127.0.0.1:5000  - admin login: admin@rebuild.ai / admin123

## Train AI model (optional)
Add images to `dataset/<category>/` then run `python train_model.py`.
