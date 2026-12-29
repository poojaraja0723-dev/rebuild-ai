import os, uuid
from functools import wraps
from flask import (Flask, render_template, request, redirect, url_for, session,
                   flash, jsonify, abort, g)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from sqlalchemy import func
from config import Config
from models import db, User, Material, MaterialRequest, Need, Notification
import ai_engine

app = Flask(__name__)
app.config.from_object(Config)
db.init_app(app)
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

CATEGORIES = ai_engine.CATEGORIES + ["other"]
CONDITIONS = ["new", "good", "fair", "used"]
# Approximate per-unit weight (kg) and CO2e avoided (kg) used for waste-recovery tracking
WEIGHT_KG = {"brick": 3.0, "cement": 50.0, "wood": 8.0, "steel": 15.0, "tile": 2.0, "glass": 10.0, "other": 5.0}
CO2_PER_KG = {"brick": 0.24, "cement": 0.9, "wood": 0.3, "steel": 1.9, "tile": 0.8, "glass": 0.85, "other": 0.5}

def init_db():
    with app.app_context():
        db.create_all()
        if not User.query.filter_by(role="admin").first():
            db.session.add(User(name="Admin", email="admin@rebuild.ai", role="admin",
                                password=generate_password_hash("admin123")))
            db.session.commit()

# ---------- helpers ----------
@app.before_request
def load_user():
    g.user = db.session.get(User, session["uid"]) if "uid" in session else None

@app.context_processor
def inject():
    unread = Notification.query.filter_by(user_id=g.user.id, is_read=False).count() if g.user else 0
    return dict(user=g.user, unread=unread, CATEGORIES=CATEGORIES, CONDITIONS=CONDITIONS,
                MAPS_KEY=app.config["GOOGLE_MAPS_API_KEY"],
                DEF_LAT=app.config["DEFAULT_LAT"], DEF_LNG=app.config["DEFAULT_LNG"])

def login_required(f):
    @wraps(f)
    def w(*a, **k):
        if not g.user:
            flash("Please log in first.", "warn"); return redirect(url_for("login"))
        return f(*a, **k)
    return w

def admin_required(f):
    @wraps(f)
    @login_required
    def w(*a, **k):
        if g.user.role != "admin": abort(403)
        return f(*a, **k)
    return w

def notify(uid, msg, link=None):
    db.session.add(Notification(user_id=uid, message=msg, link=link))

def allowed(fn):
    return "." in fn and fn.rsplit(".", 1)[1].lower() in app.config["ALLOWED_EXT"]

def save_image(file):
    if not file or not file.filename or not allowed(file.filename):
        return None
    name = uuid.uuid4().hex + "_" + secure_filename(file.filename)
    file.save(os.path.join(app.config["UPLOAD_FOLDER"], name))
    return name

def fnum(v, d=None):
    try: return float(v)
    except (TypeError, ValueError): return d

def impact():
    rows = db.session.query(Material.category, func.sum(Material.initial_qty - Material.quantity)).group_by(Material.category).all()
    kg = sum((q or 0) * WEIGHT_KG.get(c, 5) for c, q in rows)
    co2 = sum((q or 0) * WEIGHT_KG.get(c, 5) * CO2_PER_KG.get(c, .5) for c, q in rows)
    money = db.session.query(func.sum(MaterialRequest.quantity * Material.price)).join(Material).filter(MaterialRequest.status == "approved").scalar() or 0
    return dict(kg=round(kg, 1), co2=round(co2, 1), listed=Material.query.count(),
                donated=MaterialRequest.query.filter_by(status="approved").count(),
                users=User.query.count(), by_cat={c: round(q or 0, 1) for c, q in rows})

# ---------- auth ----------
@app.route("/")
def index():
    latest = Material.query.filter_by(status="available").order_by(Material.created.desc()).limit(6).all()
    return render_template("index.html", latest=latest, stats=impact())

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        f = request.form
        email = f["email"].strip().lower()
        if len(f["password"]) < 6:
            flash("Password must be at least 6 characters.", "error")
        elif User.query.filter_by(email=email).first():
            flash("Email already registered.", "error")
        else:
            role = f.get("role", "donor")
            if role not in ("donor", "receiver"): role = "donor"
            db.session.add(User(name=f["name"].strip(), email=email, phone=f.get("phone"),
                                role=role, password=generate_password_hash(f["password"])))
            db.session.commit()
            flash("Registered! Please log in.", "ok")
            return redirect(url_for("login"))
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = User.query.filter_by(email=request.form["email"].strip().lower()).first()
        if u and u.active and check_password_hash(u.password, request.form["password"]):
            session["uid"] = u.id
            return redirect(url_for("admin" if u.role == "admin" else "dashboard"))
        flash("Invalid credentials or account disabled.", "error")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear(); return redirect(url_for("index"))

# ---------- materials ----------
@app.route("/dashboard")
@login_required
def dashboard():
    mine = Material.query.filter_by(donor_id=g.user.id).order_by(Material.created.desc()).all()
    return render_template("dashboard.html", mine=mine, stats=impact())

@app.route("/api/identify", methods=["POST"])
@login_required
def api_identify():
    f = request.files.get("image")
    if not f or not allowed(f.filename): return jsonify(error="Invalid image"), 400
    tmp = os.path.join(app.config["UPLOAD_FOLDER"], "tmp_" + uuid.uuid4().hex + ".jpg")
    f.save(tmp)
    try: res = ai_engine.identify(tmp)
    finally: os.remove(tmp)
    res.pop("probs", None)
    return jsonify(res)

@app.route("/upload", methods=["GET", "POST"])
@login_required
def upload():
    if request.method == "POST":
        f = request.form
        qty = fnum(f.get("quantity"))
        if not qty or qty <= 0:
            flash("Enter a valid quantity.", "error"); return redirect(url_for("upload"))
        img = save_image(request.files.get("image"))
        label = conf = None
        if img:
            r = ai_engine.identify(os.path.join(app.config["UPLOAD_FOLDER"], img))
            label, conf = r["label"], r["confidence"]
        cat = f.get("category") or label or "other"
        m = Material(donor_id=g.user.id, name=f["name"].strip(), category=cat, quantity=qty, initial_qty=qty,
                     unit=f.get("unit", "pcs"), condition=f.get("condition", "good"),
                     description=f.get("description"), price=fnum(f.get("price"), 0) or 0,
                     address=f.get("address"), lat=fnum(f.get("lat")), lng=fnum(f.get("lng")),
                     image=img, ai_label=label, ai_conf=conf)
        db.session.add(m); db.session.commit()
        # tell receivers whose saved needs match
        for n in Need.query.filter_by(category=cat).all():
            if n.receiver_id != g.user.id:
                notify(n.receiver_id, "New %s listed that matches your need: %s" % (cat, m.name), url_for("material", mid=m.id))
        db.session.commit()
        flash("Material listed successfully.", "ok")
        return redirect(url_for("material", mid=m.id))
    return render_template("upload.html")

@app.route("/search")
def search():
    q = request.args.get("q", "").strip()
    cat = request.args.get("category", "")
    cond = request.args.get("condition", "")
    free = request.args.get("free")
    lat, lng = fnum(request.args.get("lat")), fnum(request.args.get("lng"))
    radius = fnum(request.args.get("radius"))
    qs = Material.query.filter(Material.status == "available", Material.quantity > 0)
    if q: qs = qs.filter(db.or_(Material.name.ilike("%" + q + "%"), Material.description.ilike("%" + q + "%"), Material.address.ilike("%" + q + "%")))
    if cat: qs = qs.filter_by(category=cat)
    if cond: qs = qs.filter_by(condition=cond)
    if free: qs = qs.filter(Material.price == 0)
    items = []
    for m in qs.order_by(Material.created.desc()).all():
        d = ai_engine.haversine(lat, lng, m.lat, m.lng) if lat is not None and lng is not None else None
        if radius and d is not None and d > radius: continue
        if radius and lat is not None and d is None: continue
        items.append((m, round(d, 1) if d is not None else None))
    if lat is not None: items.sort(key=lambda x: (x[1] is None, x[1] or 0))
    return render_template("search.html", items=items, args=request.args)

@app.route("/material/<int:mid>")
def material(mid):
    m = db.session.get(Material, mid) or abort(404)
    return render_template("material.html", m=m)

@app.route("/material/<int:mid>/update", methods=["POST"])
@login_required
def update_material(mid):
    m = db.session.get(Material, mid) or abort(404)
    if m.donor_id != g.user.id and g.user.role != "admin": abort(403)
    q = fnum(request.form.get("quantity"))
    if q is not None and q >= 0:
        m.quantity = q
        if q > (m.initial_qty or 0): m.initial_qty = q
    if request.form.get("status") in ("available", "reserved", "donated"):
        m.status = request.form["status"]
    db.session.commit(); flash("Availability updated.", "ok")
    return redirect(request.referrer or url_for("dashboard"))

@app.route("/material/<int:mid>/delete", methods=["POST"])
@login_required
def delete_material(mid):
    m = db.session.get(Material, mid) or abort(404)
    if m.donor_id != g.user.id and g.user.role != "admin": abort(403)
    MaterialRequest.query.filter_by(material_id=mid).delete()
    db.session.delete(m); db.session.commit(); flash("Listing deleted.", "ok")
    return redirect(request.referrer or url_for("dashboard"))

# ---------- requests ----------
@app.route("/material/<int:mid>/request", methods=["POST"])
@login_required
def make_request(mid):
    m = db.session.get(Material, mid) or abort(404)
    q = fnum(request.form.get("quantity"))
    if m.donor_id == g.user.id: flash("You cannot request your own material.", "error")
    elif not q or q <= 0 or q > m.quantity: flash("Invalid quantity (max %s)." % m.quantity, "error")
    elif m.status != "available": flash("Material is not available.", "error")
    else:
        db.session.add(MaterialRequest(material_id=m.id, receiver_id=g.user.id, quantity=q, message=request.form.get("message")))
        notify(m.donor_id, "%s requested %s %s of %s" % (g.user.name, q, m.unit, m.name), url_for("requests_page"))
        db.session.commit(); flash("Request sent to donor.", "ok")
    return redirect(url_for("material", mid=mid))

@app.route("/requests")
@login_required
def requests_page():
    incoming = (MaterialRequest.query.join(Material).filter(Material.donor_id == g.user.id)
                .order_by(MaterialRequest.created.desc()).all())
    outgoing = MaterialRequest.query.filter_by(receiver_id=g.user.id).order_by(MaterialRequest.created.desc()).all()
    return render_template("requests.html", incoming=incoming, outgoing=outgoing)

@app.route("/requests/<int:rid>/<action>", methods=["POST"])
@login_required
def handle_request(rid, action):
    r = db.session.get(MaterialRequest, rid) or abort(404)
    m = r.material
    if m.donor_id != g.user.id: abort(403)
    if r.status != "pending": flash("Already handled.", "warn")
    elif action == "approve":
        if r.quantity > m.quantity: flash("Not enough quantity left.", "error"); return redirect(url_for("requests_page"))
        r.status = "approved"; m.quantity -= r.quantity
        if m.quantity <= 0: m.status = "donated"
        notify(r.receiver_id, "Your request for %s was APPROVED. Donor contact: %s %s" % (m.name, m.donor.email, m.donor.phone or ""), url_for("requests_page"))
        flash("Request approved.", "ok")
    elif action == "reject":
        r.status = "rejected"
        notify(r.receiver_id, "Your request for %s was rejected." % m.name, url_for("requests_page"))
        flash("Request rejected.", "ok")
    db.session.commit()
    return redirect(url_for("requests_page"))

# ---------- smart matching ----------
@app.route("/needs", methods=["GET", "POST"])
@login_required
def needs():
    if request.method == "POST":
        f = request.form
        db.session.add(Need(receiver_id=g.user.id, category=f["category"], keywords=f.get("keywords"),
                            quantity=fnum(f.get("quantity"), 1), condition=f.get("condition", "fair"),
                            lat=fnum(f.get("lat")), lng=fnum(f.get("lng"))))
        db.session.commit(); flash("Requirement saved. Matches shown below.", "ok")
        return redirect(url_for("needs"))
    mine = Need.query.filter_by(receiver_id=g.user.id).order_by(Need.created.desc()).all()
    avail = Material.query.filter(Material.status == "available", Material.quantity > 0, Material.donor_id != g.user.id).all()
    results = [(n, ai_engine.match_materials(n, avail)[:5]) for n in mine]
    return render_template("needs.html", results=results)

@app.route("/needs/<int:nid>/delete", methods=["POST"])
@login_required
def delete_need(nid):
    n = db.session.get(Need, nid) or abort(404)
    if n.receiver_id != g.user.id: abort(403)
    db.session.delete(n); db.session.commit()
    return redirect(url_for("needs"))

# ---------- notifications ----------
@app.route("/notifications")
@login_required
def notifications():
    items = Notification.query.filter_by(user_id=g.user.id).order_by(Notification.created.desc()).limit(100).all()
    html = render_template("notifications.html", items=items)
    for n in items: n.is_read = True
    db.session.commit()
    return html

# ---------- admin ----------
@app.route("/admin")
@admin_required
def admin():
    return render_template("admin.html", users=User.query.order_by(User.id).all(),
                           materials=Material.query.order_by(Material.created.desc()).all(),
                           reqs=MaterialRequest.query.order_by(MaterialRequest.created.desc()).all(), stats=impact())

@app.route("/admin/user/<int:uid>/toggle", methods=["POST"])
@admin_required
def toggle_user(uid):
    u = db.session.get(User, uid) or abort(404)
    if u.role != "admin": u.active = not u.active; db.session.commit()
    return redirect(url_for("admin"))

# ---------- REST API ----------
def mat_json(m, extra=None):
    d = dict(id=m.id, name=m.name, category=m.category, quantity=m.quantity, unit=m.unit, condition=m.condition,
             price=m.price, lat=m.lat, lng=m.lng, address=m.address, status=m.status,
             image=url_for("static", filename="uploads/" + m.image) if m.image else None)
    if extra: d.update(extra)
    return d

@app.route("/api/materials")
def api_materials():
    qs = Material.query.filter_by(status="available")
    if request.args.get("category"): qs = qs.filter_by(category=request.args["category"])
    return jsonify([mat_json(m) for m in qs.all()])

@app.route("/api/matches/<int:nid>")
@login_required
def api_matches(nid):
    n = db.session.get(Need, nid) or abort(404)
    avail = Material.query.filter(Material.status == "available", Material.quantity > 0).all()
    return jsonify([mat_json(r["material"], dict(score=r["score"], distance_km=r["distance"])) for r in ai_engine.match_materials(n, avail)])

@app.route("/api/stats")
def api_stats():
    return jsonify(impact())

if __name__ == "__main__":
    init_db()
    app.run(debug=True)
