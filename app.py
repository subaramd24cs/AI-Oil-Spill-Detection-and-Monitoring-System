import csv
import io
import json
import os
import re
import secrets
import threading
import uuid
import requests
from datetime import datetime, timedelta
from pathlib import Path
from functools import wraps
from collections import defaultdict

from dotenv import load_dotenv

load_dotenv()

from flask import (Flask, flash, jsonify, redirect, render_template, request,
                   send_file, send_from_directory, session, url_for)
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

try:
    from pymongo import MongoClient
except Exception:
    MongoClient = None

try:
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas
except Exception:
    canvas = None


BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = BASE_DIR / "uploads"
REPORT_DIR = BASE_DIR / "reports"
STORE_FILE = BASE_DIR / "data_store.json"
for directory in (UPLOAD_DIR, REPORT_DIR):
    directory.mkdir(exist_ok=True)

ALLOWED_EXTENSIONS = {"tif", "tiff", "png", "jpg", "jpeg"}
MAX_CONTENT_LENGTH = 100 * 1024 * 1024


def create_app():
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.getenv("SECRET_KEY") or secrets.token_hex(32),
        MAX_CONTENT_LENGTH=MAX_CONTENT_LENGTH,
        UPLOAD_FOLDER=str(UPLOAD_DIR),
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
    )
    if os.getenv("RAILWAY_ENVIRONMENT"):
        # Railway terminates HTTPS at its proxy: trust it for the client IP and scheme.
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
        app.config.update(SESSION_COOKIE_SECURE=True, SESSION_COOKIE_SAMESITE="Lax")
    app.login_attempts = defaultdict(list)
    app.reset_tokens = {}
    app.mongo = None
    mongo_uri = os.getenv("MONGODB_URI") or os.getenv("MONGO_URI")
    if mongo_uri and MongoClient:
        try:
            app.mongo = MongoClient(mongo_uri, serverSelectionTimeoutMS=10000)
            app.mongo.admin.command("ping")
        except Exception as error:
            # Log the error type only: messages can contain connection details.
            app.logger.error("MongoDB connection failed (%s); using file fallback.", type(error).__name__)
            app.mongo = None

    def load_store():
        if STORE_FILE.exists():
            try:
                return json.loads(STORE_FILE.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {"satellite_images": [], "detections": [], "reports": [], "users": [],
                "monitoring_jobs": [], "movement_predictions": []}

    def save_store(store):
        STORE_FILE.write_text(json.dumps(store, indent=2), encoding="utf-8")

    def db_status():
        return "Connected" if app.mongo is not None else "Unavailable (file fallback)"

    def model_status():
        models_dir = BASE_DIR / "models"
        return "Configured" if any(models_dir.glob("*")) else "Not configured"

    def login_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not session.get("user"):
                return redirect(url_for("login"))
            if session.get("expires_at") and datetime.utcnow().timestamp() > session["expires_at"]:
                session.clear()
                flash("Your session has expired. Please sign in again.", "warning")
                return redirect(url_for("login"))
            return view(*args, **kwargs)

        return wrapped

    def role_required(*roles):
        def decorator(view):
            @wraps(view)
            def wrapped(*args, **kwargs):
                if not session.get("user"):
                    return redirect(url_for("login"))
                if session["user"].get("role") not in roles:
                    flash("You do not have permission to access this resource.", "danger")
                    return redirect(url_for("dashboard"))
                return view(*args, **kwargs)
            return wrapped
        return decorator

    def get_users():
        if app.mongo is not None:
            return list(app.mongo.oilspill.users.find({}, {"_id": 0}))
        return load_store().get("users", [])

    def find_user(email):
        email = email.lower()
        return next((u for u in get_users() if u.get("email", "").lower() == email), None)

    def save_user(user):
        if app.mongo is not None:
            app.mongo.oilspill.users.update_one(
                {"email": user["email"]}, {"$set": user}, upsert=True)
        else:
            store = load_store()
            users = [u for u in store.get("users", []) if u.get("email") != user["email"]]
            users.append(user)
            store["users"] = users
            save_store(store)

    def valid_password(password):
        return (len(password) >= 12 and re.search(r"[A-Z]", password) and
                re.search(r"[a-z]", password) and re.search(r"\d", password) and
                re.search(r"[^A-Za-z0-9]", password))

    @app.before_request
    def security_checks():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)
        if session.get("user") and session.get("expires_at") and datetime.utcnow().timestamp() > session["expires_at"]:
            session.clear()
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            token = session.get("csrf_token")
            supplied = request.form.get("csrf_token") or request.headers.get("X-CSRFToken")
            if not token or not supplied or supplied != token:
                return jsonify({"error": "Invalid or missing CSRF token."}), 403

    @app.context_processor
    def template_globals():
        return {"csrf_token": session["csrf_token"], "current_year": datetime.utcnow().year,
                "db_status": db_status(), "model_status": model_status()}

    def allowed_file(filename):
        return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

    def get_images():
        if app.mongo is not None:
            return list(app.mongo.oilspill.satellite_images.find({}, {"_id": 0}).sort("created_at", -1))
        return load_store()["satellite_images"]

    def get_detections():
        if app.mongo is not None:
            return list(app.mongo.oilspill.detections.find({}, {"_id": 0}).sort("created_at", -1))
        return load_store()["detections"]

    def now_iso():
        return datetime.utcnow().isoformat() + "Z"

    @app.route("/")
    def index():
        return redirect(url_for("dashboard" if session.get("user") else "login"))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            key = request.remote_addr or "unknown"
            recent = [t for t in app.login_attempts[key] if datetime.utcnow().timestamp() - t < 900]
            app.login_attempts[key] = recent
            if len(recent) >= 5:
                flash("Too many failed login attempts. Try again later.", "danger")
                return render_template("login.html")
            user = find_user(email)
            if not user or not check_password_hash(user.get("password_hash", ""), password):
                app.login_attempts[key].append(datetime.utcnow().timestamp())
                flash("Invalid email or password.", "danger")
                return render_template("login.html")
            app.login_attempts[key] = []
            session.permanent = request.form.get("remember") == "on"
            session["user"] = {"id": user["id"], "name": user["name"], "email": user["email"], "role": user.get("role", "VIEWER")}
            lifetime = timedelta(days=30) if session.permanent else timedelta(hours=8)
            session["expires_at"] = (datetime.utcnow() + lifetime).timestamp()
            return redirect(url_for("dashboard"))
        return render_template("login.html")

    @app.route("/signup", methods=["GET", "POST"])
    def signup():
        if request.method == "POST":
            name = request.form.get("full_name", "").strip()
            email = request.form.get("email", "").strip().lower()
            phone = request.form.get("phone", "").strip()
            password = request.form.get("password", "")
            confirm = request.form.get("confirm_password", "")
            organization = request.form.get("organization", "").strip()
            if not name or not email or not phone:
                flash("Full name, email, and phone number are required.", "danger")
                return render_template("signup.html")
            if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
                flash("Enter a valid email address.", "danger")
                return render_template("signup.html")
            if not valid_password(password):
                flash("Password must be 12+ characters and include uppercase, lowercase, number and symbol.", "danger")
                return render_template("signup.html")
            if password != confirm:
                flash("Passwords do not match.", "danger")
                return render_template("signup.html")
            if find_user(email):
                flash("An account with this email already exists.", "danger")
                return render_template("signup.html")
            user = {"id": secrets.token_hex(8), "name": name, "email": email, "phone": phone,
                    "organization": organization, "role": "RESEARCHER",
                    "password_hash": generate_password_hash(password), "created_at": now_iso()}
            save_user(user)
            flash("Registration successful. Sign in to continue.", "success")
            return redirect(url_for("login"))
        return render_template("signup.html")

    @app.route("/forgot-password", methods=["GET", "POST"])
    def forgot_password():
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            user = find_user(email)
            if user:
                token = secrets.token_urlsafe(32)
                app.reset_tokens[token] = {"email": email, "expires": (datetime.utcnow() + timedelta(minutes=30)).timestamp()}
                app.logger.info("Password reset link: %s", url_for("reset_password", token=token, _external=True))
            flash("If an account exists for that email, password reset instructions have been prepared.", "success")
            return redirect(url_for("login"))
        return render_template("forgot_password.html")

    @app.route("/reset-password/<token>", methods=["GET", "POST"])
    def reset_password(token):
        record = app.reset_tokens.get(token)
        if not record or record["expires"] < datetime.utcnow().timestamp():
            app.reset_tokens.pop(token, None)
            flash("This reset link is invalid or has expired.", "danger")
            return redirect(url_for("forgot_password"))
        if request.method == "POST":
            password = request.form.get("password", "")
            confirm = request.form.get("confirm_password", "")
            if not valid_password(password):
                flash("Password must be 12+ characters and include uppercase, lowercase, number and symbol.", "danger")
            elif password != confirm:
                flash("Passwords do not match.", "danger")
            else:
                user = find_user(record["email"])
                if not user:
                    flash("Account no longer exists.", "danger")
                else:
                    user["password_hash"] = generate_password_hash(password)
                    save_user(user)
                    app.reset_tokens.pop(token, None)
                    flash("Password reset successful. Sign in to continue.", "success")
                    return redirect(url_for("login"))
        return render_template("reset_password.html")

    @app.route("/logout")
    def logout():
        session.clear()
        flash("You have been logged out.", "success")
        return redirect(url_for("login"))

    @app.route("/dashboard")
    @login_required
    def dashboard():
        detections = get_detections()
        return render_template("dashboard.html", detections=detections[-10:], images=get_images())

    @app.route("/satellite-images")
    @login_required
    @role_required("ADMIN", "RESEARCHER")
    def satellite_images():
        return render_template("satellite_images.html", images=get_images())

    @app.route("/satellite-search")
    @login_required
    @role_required("ADMIN", "RESEARCHER")
    def satellite_search_page():
        return render_template("satellite_search.html")

    @app.route("/movement")
    @login_required
    @role_required("ADMIN", "RESEARCHER", "VIEWER")
    def movement_page():
        return render_template("movement.html")

    @app.route("/notifications")
    @login_required
    def notifications_page():
        return render_template("notifications.html")

    @app.route("/users")
    @login_required
    @role_required("ADMIN")
    def users_page():
        return render_template("users.html", users=get_users())

    @app.route("/uploads/<path:filename>")
    @login_required
    def uploaded_file(filename):
        return send_from_directory(app.config["UPLOAD_FOLDER"], filename)

    @app.route("/dataset/demo/satellite_images/<path:filename>")
    @login_required
    def demo_image(filename):
        return send_from_directory(BASE_DIR / "dataset" / "demo" / "satellite_images", filename)

    @app.route("/api/images", methods=["GET", "POST"])
    @login_required
    @role_required("ADMIN", "RESEARCHER")
    def api_images():
        if request.method == "GET":
            return jsonify(get_images())

        file = request.files.get("image")
        if not file or file.filename == "":
            return jsonify({"error": "A satellite image file is required."}), 400
        if not allowed_file(file.filename):
            return jsonify({"error": "Unsupported file type."}), 400

        filename = f"{datetime.utcnow().strftime('%Y%m%d%H%M%S')}_{secure_filename(file.filename)}"
        path = UPLOAD_DIR / filename
        file.save(path)
        acquisition_date = request.form.get("acquisition_date") or ""
        satellite = request.form.get("satellite") or "Not specified"
        item = {
            "id": secrets.token_hex(8),
            "filename": filename,
            "original_filename": file.filename,
            "acquisition_date": acquisition_date,
            "satellite": satellite,
            "size": path.stat().st_size,
            "created_at": now_iso(),
            "georeferenced": False,
            "metadata": "Geospatial metadata was not provided. Use a GeoTIFF with embedded CRS/geotransform for coordinate analysis.",
        }
        if app.mongo is not None:
            app.mongo.oilspill.satellite_images.insert_one(item.copy())
        else:
            store = load_store()
            store["satellite_images"].insert(0, item)
            save_store(store)
        return jsonify({"message": "Image uploaded.", "image": item})

    @app.route("/ai-detection")
    @login_required
    @role_required("ADMIN", "RESEARCHER")
    def ai_detection():
        return render_template("ai_detection.html", images=get_images())

    @app.route("/api/detect", methods=["POST"])
    @login_required
    @role_required("ADMIN", "RESEARCHER")
    def api_detect():
        image_id = request.json.get("image_id") if request.is_json else request.form.get("image_id")
        image = next((item for item in get_images() if item["id"] == image_id), None)
        if not image:
            return jsonify({"error": "Select a valid uploaded satellite image."}), 400

        cnn_path = BASE_DIR / "models" / "cnn_model.h5"
        unet_path = BASE_DIR / "models" / "unet_model.h5"
        if not cnn_path.exists() or not unet_path.exists():
            return jsonify({
                "error": "Real inference is unavailable.",
                "details": "Place compatible trained CNN and U-Net model files in models/cnn_model.h5 and models/unet_model.h5, then configure and implement model loading/inference."
            }), 503
        return jsonify({"error": "Model integration endpoint is not implemented yet."}), 501

    @app.route("/map")
    @login_required
    @role_required("ADMIN", "RESEARCHER", "VIEWER")
    def detection_map():
        return render_template("map.html", detections=get_detections())

    @app.route("/analytics")
    @login_required
    @role_required("ADMIN", "RESEARCHER")
    def analytics():
        return render_template("analytics.html", detections=get_detections(), images=get_images())

    @app.route("/history")
    @login_required
    @role_required("ADMIN", "RESEARCHER", "VIEWER")
    def history():
        return render_template("history.html", detections=get_detections())

    @app.route("/api/detections")
    @login_required
    @role_required("ADMIN", "RESEARCHER", "VIEWER")
    def api_detections():
        return jsonify(get_detections())

    @app.route("/api/detections/<detection_id>", methods=["DELETE"])
    @login_required
    @role_required("ADMIN")
    def delete_detection(detection_id):
        if app.mongo is not None:
            app.mongo.oilspill.detections.delete_one({"id": detection_id})
        else:
            store = load_store()
            store["detections"] = [d for d in store["detections"] if d.get("id") != detection_id]
            save_store(store)
        return jsonify({"message": "Detection deleted."})

    @app.route("/reports")
    @login_required
    @role_required("ADMIN", "RESEARCHER", "VIEWER")
    def reports():
        return render_template("reports.html", detections=get_detections())

    @app.route("/api/reports/<detection_id>/csv")
    @login_required
    @role_required("ADMIN", "RESEARCHER", "VIEWER")
    def report_csv(detection_id):
        detection = next((d for d in get_detections() if d.get("id") == detection_id), None)
        if not detection:
            return jsonify({"error": "Detection not found."}), 404
        output = io.StringIO()
        writer = csv.writer(output)
        for key, value in detection.items():
            writer.writerow([key, value])
        return send_file(io.BytesIO(output.getvalue().encode("utf-8")), mimetype="text/csv",
                         as_attachment=True, download_name=f"detection-{detection_id}.csv")

    @app.route("/api/reports/<detection_id>/pdf")
    @login_required
    @role_required("ADMIN", "RESEARCHER", "VIEWER")
    def report_pdf(detection_id):
        detection = next((d for d in get_detections() if d.get("id") == detection_id), None)
        if not detection:
            return jsonify({"error": "Detection not found."}), 404
        if canvas is None:
            return jsonify({"error": "ReportLab is not installed."}), 503
        output = io.BytesIO()
        pdf = canvas.Canvas(output)
        pdf.setTitle("AI-Based Oil Spill Detection Report")
        pdf.drawString(50, 760, "AI-BASED OIL SPILL DETECTION AND MONITORING SYSTEM")
        y = 720
        for key, value in detection.items():
            if y < 60:
                pdf.showPage()
                y = 760
            pdf.drawString(50, y, f"{key}: {value}")
            y -= 18
        pdf.save()
        output.seek(0)
        return send_file(output, mimetype="application/pdf", as_attachment=True,
                         download_name=f"detection-{detection_id}.pdf")

    @app.route("/settings")
    @login_required
    @role_required("ADMIN")
    def settings():
        return render_template("settings.html")

    @app.route("/api/settings/database")
    @login_required
    @role_required("ADMIN")
    def settings_database():
        return jsonify({"database": db_status(), "mongo_configured": app.mongo is not None})

    @app.route("/api/demo/jobs", methods=["POST"])
    @login_required
    @role_required("ADMIN", "RESEARCHER")
    def create_demo_job():
        payload = request.get_json(silent=True) or {}
        image_id = payload.get("image_id")
        metadata_path = BASE_DIR / "dataset" / "demo" / "metadata.csv"
        if not metadata_path.exists():
            return jsonify({"error": "Demo dataset is unavailable."}), 404
        rows = {row["image_id"]: row for row in csv.DictReader(metadata_path.open(newline="", encoding="utf-8"))}
        if image_id not in rows:
            return jsonify({"error": "Select a valid synthetic demo image."}), 400
        job_id = str(uuid.uuid4())
        job = {"id": job_id, "image_id": image_id, "status": "QUEUED", "progress": 0,
               "data_origin": "SYNTHETIC DEMO DATA", "created_at": now_iso()}

        def run_demo_job():
            job["status"] = "PROCESSING"
            job["progress"] = 50
            mask_path = BASE_DIR / "dataset" / "demo" / "masks" / (
                "synthetic_mask_" + str(int(image_id.split("-")[1])).zfill(2) + ".png")
            from PIL import Image
            import numpy as np
            mask = np.array(Image.open(mask_path).convert("L"))
            coverage = float((mask > 0).mean())
            row = rows[image_id]
            job["progress"] = 100
            job["status"] = "COMPLETED"
            job["completed_at"] = now_iso()
            job["result"] = {
                "status": "POSSIBLE" if coverage > 0.01 else "NO_SPILL_LIKE",
                "estimated_area_km2": round(coverage * 100, 3),
                "confidence": None,
                "data_origin": "SYNTHETIC DEMO DATA",
                "latitude": row["latitude"],
                "longitude": row["longitude"],
            }
            if coverage > 0.01:
                lat = float(row["latitude"])
                lon = float(row["longitude"])
                detection = {
                    "id": "RUN-" + job_id[:8],
                    "demo_id": "RUN-" + job_id[:8],
                    "image_id": "DEMO-" + str(int(image_id.split("-")[1])).zfill(3),
                    "status": "Potential spill",
                    "severity": "Medium",
                    "confidence": None,
                    "affected_area": round(coverage * 100, 3),
                    "latitude": lat,
                    "longitude": lon,
                    "date": row["acquisition_date"],
                    "created_at": now_iso(),
                    "data_origin": "SYNTHETIC DEMO DATA",
                    "boundary": [[lat - 0.035, lon - 0.035], [lat - 0.035, lon + 0.035],
                                 [lat + 0.035, lon + 0.035], [lat + 0.035, lon - 0.035]],
                }
                if app.mongo is not None:
                    app.mongo.oilspill.detections.update_one(
                        {"demo_id": detection["demo_id"]}, {"$set": detection}, upsert=True)
                else:
                    store = load_store()
                    store.setdefault("detections", [])
                    store["detections"] = [d for d in store["detections"]
                                           if d.get("demo_id") != detection["demo_id"]]
                    store["detections"].insert(0, detection)
                    save_store(store)
            store = load_store()
            store.setdefault("monitoring_jobs", [])
            prior = [j for j in store["monitoring_jobs"] if j.get("id") != job_id]
            prior.insert(0, job.copy())
            store["monitoring_jobs"] = prior
            save_store(store)

        store = load_store()
        store.setdefault("monitoring_jobs", [])
        store["monitoring_jobs"].insert(0, job)
        save_store(store)
        threading.Thread(target=run_demo_job, daemon=True).start()
        return jsonify(job), 202

    @app.route("/api/jobs/<job_id>")
    @login_required
    def get_job(job_id):
        store = load_store()
        job = next((j for j in store.get("monitoring_jobs", []) if j.get("id") == job_id), None)
        if not job:
            return jsonify({"error": "Job not found."}), 404
        return jsonify(job)

    @app.route("/api/demo/images")
    @login_required
    def demo_images():
        path = BASE_DIR / "dataset" / "demo" / "metadata.csv"
        if not path.exists():
            return jsonify([])
        return jsonify(list(csv.DictReader(path.open(newline="", encoding="utf-8"))))

    @app.route("/api/demo/load", methods=["POST"])
    @login_required
    @role_required("ADMIN", "RESEARCHER")
    def load_demo_dataset():
        metadata_path = BASE_DIR / "dataset" / "demo" / "metadata.csv"
        detections_path = BASE_DIR / "dataset" / "demo" / "detections.csv"
        if not metadata_path.exists() or not detections_path.exists():
            return jsonify({"error": "Demo dataset files are unavailable."}), 404

        metadata_rows = list(csv.DictReader(metadata_path.open(newline="", encoding="utf-8")))
        detection_rows = list(csv.DictReader(detections_path.open(newline="", encoding="utf-8")))
        metadata_by_id = {row["image_id"]: row for row in metadata_rows}
        images_added = detections_added = 0

        for row in metadata_rows:
            image = {
                "id": "DEMO-" + row["image_id"].split("-", 1)[-1],
                "demo_id": row["image_id"],
                "filename": row["filename"],
                "original_filename": row["filename"],
                "acquisition_date": row["acquisition_date"],
                "satellite": row["satellite_name"],
                "label": row["label"],
                "latitude": float(row["latitude"]),
                "longitude": float(row["longitude"]),
                "created_at": now_iso(),
                "georeferenced": True,
                "data_origin": "SYNTHETIC DEMO DATA",
                "metadata": "SYNTHETIC DEMO DATA - not a real satellite observation.",
            }
            if app.mongo is not None:
                result = app.mongo.oilspill.satellite_images.update_one(
                    {"demo_id": row["image_id"]}, {"$set": image}, upsert=True)
                images_added += 1 if result.upserted_id is not None else 0
            else:
                store = load_store()
                existing = next((i for i in store.setdefault("satellite_images", [])
                                 if i.get("demo_id") == row["image_id"]), None)
                if existing is None:
                    store["satellite_images"].insert(0, image)
                    images_added += 1
                    save_store(store)

        for row in detection_rows:
            metadata = metadata_by_id.get(row["image_id"])
            if not metadata:
                continue
            lat = float(metadata["latitude"])
            lon = float(metadata["longitude"])
            is_possible = row["status"] == "POSSIBLE"
            detection = {
                "id": row["detection_id"],
                "demo_id": row["detection_id"],
                "image_id": "DEMO-" + row["image_id"].split("-", 1)[-1],
                "status": "Potential spill" if is_possible else "No spill",
                "severity": row["severity"],
                "confidence": float(row["confidence"]),
                "affected_area": float(row["estimated_area_km2"]),
                "latitude": lat,
                "longitude": lon,
                "date": metadata["acquisition_date"],
                "created_at": metadata["acquisition_date"] + "T00:00:00Z",
                "data_origin": "SYNTHETIC DEMO DATA",
                "boundary": [
                    [lat - 0.035, lon - 0.035],
                    [lat - 0.035, lon + 0.035],
                    [lat + 0.035, lon + 0.035],
                    [lat + 0.035, lon - 0.035],
                ] if is_possible else None,
            }
            if app.mongo is not None:
                result = app.mongo.oilspill.detections.update_one(
                    {"demo_id": row["detection_id"]}, {"$set": detection}, upsert=True)
                detections_added += 1 if result.upserted_id is not None else 0
            else:
                store = load_store()
                existing = next((d for d in store.setdefault("detections", [])
                                 if d.get("demo_id") == row["detection_id"]), None)
                if existing is None:
                    store["detections"].insert(0, detection)
                    detections_added += 1
                    save_store(store)

        return jsonify({
            "message": "Demo dataset loaded.",
            "database": "MongoDB" if app.mongo is not None else "File fallback",
            "images_added": images_added,
            "detections_added": detections_added,
            "data_origin": "SYNTHETIC DEMO DATA",
        })

    @app.route("/api/demo/reset", methods=["POST"])
    @login_required
    @role_required("ADMIN", "RESEARCHER")
    def reset_demo_dataset():
        if app.mongo is not None:
            app.mongo.oilspill.satellite_images.delete_many({"data_origin": "SYNTHETIC DEMO DATA"})
            app.mongo.oilspill.detections.delete_many({"data_origin": "SYNTHETIC DEMO DATA"})
            jobs_removed = app.mongo.oilspill.monitoring_jobs.delete_many(
                {"data_origin": "SYNTHETIC DEMO DATA"}).deleted_count if hasattr(app.mongo.oilspill, "monitoring_jobs") else 0
        else:
            store = load_store()
            store["satellite_images"] = [i for i in store.get("satellite_images", [])
                                         if i.get("data_origin") != "SYNTHETIC DEMO DATA"]
            store["detections"] = [d for d in store.get("detections", [])
                                   if d.get("data_origin") != "SYNTHETIC DEMO DATA"]
            store["monitoring_jobs"] = [j for j in store.get("monitoring_jobs", [])
                                        if j.get("data_origin") != "SYNTHETIC DEMO DATA"]
            save_store(store)
        return jsonify({"message": "Demo data reset.", "data_origin": "SYNTHETIC DEMO DATA"})

    @app.route("/api/satellite/search")
    @login_required
    @role_required("ADMIN", "RESEARCHER")
    def satellite_search():
        access_token = os.getenv("COPERNICUS_ACCESS_TOKEN")
        client_id = os.getenv("COPERNICUS_CLIENT_ID")
        client_secret = os.getenv("COPERNICUS_CLIENT_SECRET")
        if not access_token and not (client_id and client_secret):
            return jsonify({
                "error": "Copernicus Data Space is not configured.",
                "instructions": "Set COPERNICUS_ACCESS_TOKEN or COPERNICUS_CLIENT_ID and COPERNICUS_CLIENT_SECRET."
            }), 503
        if not access_token:
            token_response = requests.post(
                "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token",
                data={"grant_type": "client_credentials", "client_id": client_id,
                      "client_secret": client_secret}, timeout=20)
            token_response.raise_for_status()
            access_token = token_response.json().get("access_token")
        bbox = request.args.get("bbox")
        start = request.args.get("start")
        end = request.args.get("end")
        if not all((bbox, start, end)):
            return jsonify({"error": "bbox, start, and end parameters are required."}), 400
        coordinates = [float(v) for v in bbox.split(",")]
        if len(coordinates) != 4:
            return jsonify({"error": "bbox must contain west,south,east,north."}), 400
        west, south, east, north = coordinates
        geometry = f"geography'SRID=4326;POLYGON(({west} {south},{east} {south},{east} {north},{west} {north},{west} {south}))'"
        params = {
            "$filter": f"Collection/Name eq 'SENTINEL-1' and OData.CSC.Intersects(area={geometry}) and ContentDate/Start gt {start}T00:00:00.000Z and ContentDate/Start lt {end}T23:59:59.999Z",
            "$top": request.args.get("limit", "20"),
            "$orderby": "ContentDate/Start desc",
        }
        response = requests.get("https://catalogue.dataspace.copernicus.eu/odata/v1/Products",
                                params=params, headers={"Authorization": f"Bearer {access_token}"}, timeout=30)
        response.raise_for_status()
        return jsonify({"source": "Copernicus Data Space Ecosystem", "products": response.json().get("value", [])})

    @app.route("/api/users/<user_id>/role", methods=["PATCH"])
    @login_required
    @role_required("ADMIN")
    def update_user_role(user_id):
        role = (request.get_json(silent=True) or {}).get("role")
        if role not in ("ADMIN", "RESEARCHER", "VIEWER"):
            return jsonify({"error": "Invalid role."}), 400
        user = next((u for u in get_users() if u.get("id") == user_id), None)
        if not user:
            return jsonify({"error": "User not found."}), 404
        user["role"] = role
        save_user(user)
        return jsonify({"message": "User role updated.", "role": role})

    @app.route("/api/notification/status")
    @login_required
    def notification_status():
        return jsonify({
            "email": bool(os.getenv("SMTP_HOST") and os.getenv("SMTP_USER") and os.getenv("SMTP_PASSWORD")),
            "sms": bool(os.getenv("TWILIO_ACCOUNT_SID") and os.getenv("TWILIO_AUTH_TOKEN") and os.getenv("TWILIO_FROM")),
            "instructions": "Configure SMTP_* or Twilio environment variables; no credentials are stored in source."
        })

    @app.route("/api/movement/demo")
    @login_required
    def demo_movement():
        wind_path = BASE_DIR / "dataset" / "demo" / "wind_data.csv"
        current_path = BASE_DIR / "dataset" / "demo" / "ocean_current.csv"
        if not wind_path.exists() or not current_path.exists():
            return jsonify({"error": "Synthetic environmental data unavailable."}), 404
        wind = next(csv.DictReader(wind_path.open(newline="", encoding="utf-8")))
        current = next(csv.DictReader(current_path.open(newline="", encoding="utf-8")))
        return jsonify({
            "data_origin": "SYNTHETIC DEMO DATA",
            "estimate_type": "Simple vector demonstration",
            "assumptions": ["No hydrodynamic model", "Constant synthetic wind/current", "Not suitable for operations"],
            "wind": wind,
            "ocean_current": current,
            "status": "DEMO_ESTIMATE_ONLY",
        })

    @app.errorhandler(413)
    def too_large(error):
        return jsonify({"error": "File exceeds the 100 MB upload limit."}), 413

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 5000)), debug=os.getenv("FLASK_DEBUG") == "1")
