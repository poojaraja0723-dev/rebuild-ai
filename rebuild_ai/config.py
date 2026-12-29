import os
BASE = os.path.abspath(os.path.dirname(__file__))

class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "change-this-secret")
    # EDIT your MySQL username/password here (database name: rebuild_ai)
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", "mysql+pymysql://root:@localhost/rebuild_ai")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    UPLOAD_FOLDER = os.path.join(BASE, "static", "uploads")
    MAX_CONTENT_LENGTH = 8 * 1024 * 1024
    ALLOWED_EXT = {"png", "jpg", "jpeg", "webp"}
    # Put your Google Maps JavaScript API key here (optional; app works without it)
    GOOGLE_MAPS_API_KEY = os.environ.get("GOOGLE_MAPS_API_KEY", "")
    DEFAULT_LAT = 13.0827   # Chennai
    DEFAULT_LNG = 80.2707
