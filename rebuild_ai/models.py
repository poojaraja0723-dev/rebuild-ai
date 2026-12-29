from datetime import datetime
from flask_sqlalchemy import SQLAlchemy
db = SQLAlchemy()

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    phone = db.Column(db.String(20))
    password = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), default="donor")  # donor / receiver / admin
    active = db.Column(db.Boolean, default=True)
    created = db.Column(db.DateTime, default=datetime.utcnow)

class Material(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    donor_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    name = db.Column(db.String(150), nullable=False)
    category = db.Column(db.String(30), nullable=False)
    quantity = db.Column(db.Float, nullable=False)
    unit = db.Column(db.String(20), default="pcs")
    condition = db.Column(db.String(20), default="good")  # new/good/fair/used
    description = db.Column(db.Text)
    price = db.Column(db.Float, default=0)  # 0 = free
    address = db.Column(db.String(255))
    lat = db.Column(db.Float)
    lng = db.Column(db.Float)
    image = db.Column(db.String(255))
    ai_label = db.Column(db.String(30))
    ai_conf = db.Column(db.Float)
    status = db.Column(db.String(20), default="available")  # available/reserved/donated
    initial_qty = db.Column(db.Float)
    created = db.Column(db.DateTime, default=datetime.utcnow)
    donor = db.relationship("User", backref="materials")

class MaterialRequest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    material_id = db.Column(db.Integer, db.ForeignKey("material.id"), nullable=False)
    receiver_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    quantity = db.Column(db.Float, nullable=False)
    message = db.Column(db.Text)
    status = db.Column(db.String(20), default="pending")  # pending/approved/rejected
    created = db.Column(db.DateTime, default=datetime.utcnow)
    material = db.relationship("Material", backref="requests")
    receiver = db.relationship("User")

class Need(db.Model):
    """A receiver's requirement, used by the smart matching engine."""
    id = db.Column(db.Integer, primary_key=True)
    receiver_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    category = db.Column(db.String(30), nullable=False)
    keywords = db.Column(db.String(255))
    quantity = db.Column(db.Float, nullable=False)
    condition = db.Column(db.String(20), default="fair")
    lat = db.Column(db.Float)
    lng = db.Column(db.Float)
    created = db.Column(db.DateTime, default=datetime.utcnow)

class Notification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    message = db.Column(db.String(255))
    link = db.Column(db.String(255))
    is_read = db.Column(db.Boolean, default=False)
    created = db.Column(db.DateTime, default=datetime.utcnow)
