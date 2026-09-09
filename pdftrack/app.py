"""Tracked web viewer for the credentials deck + analytics dashboard.

Run locally:
    export PDFTRACK_DASH_PASSWORD=change-me
    python -m pdftrack.app                      # http://localhost:8000

Production:
    gunicorn -w 2 -b 0.0.0.0:8000 pdftrack.app:app

Routes:
    /d/<token>            the deck, one private link per contact
    /go/<token>/<action>  tracked redirect for the WhatsApp / email buttons
    /api/track            beacon endpoint used by the viewer (JSON)
    /dashboard            who opened, how often, how long, which pages   (basic auth)
    /dashboard/<token>    per-contact detail
    /dashboard.csv        export
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
from functools import wraps
from urllib.parse import quote

from flask import (Flask, Response, abort, jsonify, redirect, render_template, request,
                   send_from_directory)

from . import db

BASE_DIR = os.path.dirname(__file__)
PAGES_DIR = os.path.join(BASE_DIR, "static", "pages")

CONFIG = {
    "title": os.environ.get("PDFTRACK_TITLE", "CARVED — Credentials 2026"),
    "description": os.environ.get(
        "PDFTRACK_DESCRIPTION",
        "Branding agency, Riyadh. Our 2026 credentials and selected work.",
    ),
    "base_url": os.environ.get("PDFTRACK_BASE_URL", "http://localhost:8000").rstrip("/"),
    "whatsapp": os.environ.get("PDFTRACK_WHATSAPP", "966537611133"),
    "email": os.environ.get("PDFTRACK_EMAIL", "Info@carved-sa.com"),
    "site_url": os.environ.get("PDFTRACK_SITE_URL", "https://carved-sa.com"),
    "dash_password": os.environ.get("PDFTRACK_DASH_PASSWORD", ""),
    "public_token": "public",
}

BOT_RE = re.compile(
    r"whatsapp|facebookexternalhit|facebot|telegrambot|twitterbot|linkedinbot|slackbot|"
    r"discordbot|skypeuripreview|snapchat|imessage|applebot|googlebot|bingbot|"
    r"bot/|crawler|spider|preview|curl/|wget/",
    re.I,
)

app = Flask(__name__, static_folder=os.path.join(BASE_DIR, "static"), template_folder=os.path.join(BASE_DIR, "templates"))
app.config["JSON_AS_ASCII"] = False


# ---------------------------------------------------------------- helpers

def manifest() -> dict:
    try:
        with open(os.path.join(PAGES_DIR, "manifest.json")) as f:
            return json.load(f)
    except FileNotFoundError:
        return {"pages": 0, "width": 1600, "height": 900}


def client_ip() -> str:
    fwd = request.headers.get("X-Forwarded-For", "")
    return (fwd.split(",")[0].strip() if fwd else request.remote_addr) or ""


def is_bot() -> bool:
    return bool(BOT_RE.search(request.user_agent.string or ""))


def ensure_public_contact():
    with db.connect() as conn:
        if not db.get_contact(conn, CONFIG["public_token"]):
            db.upsert_contact(conn, CONFIG["public_token"], "Public link", "", "")


def requires_dash_auth(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        pw = CONFIG["dash_password"]
        if not pw:
            return Response(
                "Dashboard is disabled: set PDFTRACK_DASH_PASSWORD to enable it.", 503, mimetype="text/plain"
            )
        auth = request.authorization
        if not auth or auth.password != pw:
            return Response("Login required", 401, {"WWW-Authenticate": 'Basic realm="pdftrack"'})
        return fn(*a, **kw)

    return wrapper


def fmt_seconds(s) -> str:
    s = int(s or 0)
    return f"{s // 60}:{s % 60:02d}"


def fmt_ts(ts) -> str:
    return (ts or "").replace("T", " ").replace("+00:00", "") or "—"


app.jinja_env.filters["dur"] = fmt_seconds
app.jinja_env.filters["ts"] = fmt_ts


# ---------------------------------------------------------------- viewer

@app.route("/")
def index():
    ensure_public_contact()
    return redirect(f"/d/{CONFIG['public_token']}")


@app.route("/d/<token>")
def deck(token):
    if token == CONFIG["public_token"]:
        ensure_public_contact()
    with db.connect() as conn:
        contact = db.get_contact(conn, token)
        if not contact:
            abort(404)
        if is_bot():
            # WhatsApp / social link-preview fetch: record it, but it is not an open.
            db.log_event(conn, token, "preview", client_ip(), request.user_agent.string)
    m = manifest()
    return render_template("viewer.html", token=token, contact=contact, m=m, cfg=CONFIG,
                           cover_url=f"{CONFIG['base_url']}/static/pages/cover.jpg")


@app.route("/go/<token>/<action>")
def go(token, action):
    with db.connect() as conn:
        contact = db.get_contact(conn, token)
        if not contact:
            abort(404)
        if action not in ("whatsapp", "email", "site"):
            abort(404)
        if not is_bot():
            db.log_event(conn, token, action, client_ip(), request.user_agent.string,
                         visit_id=request.args.get("v"))
    name = contact["name"] if token != CONFIG["public_token"] else ""
    if action == "whatsapp":
        msg = f"Hi CARVED, I went through your credentials deck{(' — ' + name) if name else ''}. I'd like to talk."
        return redirect(f"https://wa.me/{CONFIG['whatsapp']}?text={quote(msg)}")
    if action == "email":
        return redirect(f"mailto:{CONFIG['email']}?subject={quote('CARVED credentials 2026')}")
    return redirect(CONFIG["site_url"])


@app.route("/api/track", methods=["POST"])
def track():
    """Beacon from the viewer: {"v": visit_id, "t": token, "p": {"12": 3.5, ...}}"""
    if is_bot():
        return "", 204
    data = request.get_json(force=True, silent=True) or {}
    visit_id = str(data.get("v", ""))[:64]
    token = str(data.get("t", ""))[:64]
    pages = data.get("p") or {}
    if not visit_id or not token:
        return "", 400
    n_pages = manifest()["pages"]
    with db.connect() as conn:
        if not db.get_contact(conn, token):
            return "", 404
        db.touch_visit(conn, visit_id, token, client_ip(), request.user_agent.string,
                       request.referrer or "")
        for k, secs in pages.items():
            try:
                page = int(k)
                secs = float(secs)
            except (TypeError, ValueError):
                continue
            if 1 <= page <= n_pages and 0 < secs <= 120:
                db.add_page_time(conn, visit_id, page, round(secs, 1))
    return "", 204


@app.route("/static/pages/<path:filename>")
def page_image(filename):
    resp = send_from_directory(PAGES_DIR, filename)
    resp.headers["Cache-Control"] = "public, max-age=604800"
    return resp


# ---------------------------------------------------------------- dashboard

@app.route("/dashboard")
@requires_dash_auth
def dashboard():
    with db.connect() as conn:
        rows = db.summary(conn)
        totals = db.page_totals(conn)
    m = manifest()
    max_secs = max([r["seconds"] for r in totals] or [1]) or 1
    opened = sum(1 for r in rows if r["visits"])
    return render_template("dashboard.html", rows=rows, totals=totals, max_secs=max_secs,
                           m=m, cfg=CONFIG, opened=opened)


@app.route("/dashboard/<token>")
@requires_dash_auth
def dashboard_contact(token):
    with db.connect() as conn:
        contact = db.get_contact(conn, token)
        if not contact:
            abort(404)
        visits, pages, events = db.contact_detail(conn, token)
    m = manifest()
    by_page = {p["page"]: p for p in pages}
    max_secs = max([p["seconds"] for p in pages] or [1]) or 1
    top = sorted(pages, key=lambda p: -p["seconds"])[:8]
    return render_template("contact.html", contact=contact, visits=visits, by_page=by_page,
                           max_secs=max_secs, top=top, events=events, m=m, cfg=CONFIG)


@app.route("/dashboard.csv")
@requires_dash_auth
def dashboard_csv():
    with db.connect() as conn:
        rows = db.summary(conn)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["name", "company", "phone", "link", "opens", "first_open", "last_open",
                "minutes", "pages_read", "furthest_page", "whatsapp_clicks", "email_clicks"])
    for r in rows:
        w.writerow([r["name"], r["company"], r["phone"], f"{CONFIG['base_url']}/d/{r['token']}",
                    r["visits"], r["first_open"] or "", r["last_open"] or "",
                    round((r["seconds"] or 0) / 60, 1), r["pages_read"], r["furthest_page"],
                    r["whatsapp"], r["email"]])
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=pdftrack.csv"})


@app.errorhandler(404)
def not_found(_):
    return render_template("404.html", cfg=CONFIG), 404


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8000)), debug=False)
