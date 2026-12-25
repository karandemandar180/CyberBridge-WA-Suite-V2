from flask import (
    Flask, request, redirect, url_for, render_template_string,
    flash, Response, session, abort
)
import sqlite3
import os
import csv
import io
import datetime
import json
import html
import secrets
import re
import hashlib
import hmac
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(APP_DIR, "wa_suite_v2.db")

app = Flask(__name__)

if os.environ.get("RENDER") and not os.environ.get("SECRET_KEY"):
    raise RuntimeError("Set a strong SECRET_KEY environment variable on Render.")

app.secret_key = os.environ.get("SECRET_KEY", "local-only-change-this-key")

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=bool(
        os.environ.get("RENDER") or
        os.environ.get("FLASK_ENV") == "production"
    ),
    PERMANENT_SESSION_LIFETIME=datetime.timedelta(hours=8)
)

BUSINESS_TYPES = [
    "General Business", "Retail", "Real Estate", "Education",
    "Healthcare", "Professional Services", "Legal Services",
    "Cyber Security", "Manufacturing", "Other"
]


# ---------------------------------------------------------
# DATABASE HELPERS
# ---------------------------------------------------------

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def esc(value):
    return html.escape(str(value or ""))


def h(value):
    return esc(value)


def normalize_whatsapp_number(number):
    number = re.sub(r"\D", "", str(number or ""))
    if len(number) == 10:
        number = "91" + number
    return number


def get_setting(key, default=""):
    conn = db()
    row = conn.execute(
        "SELECT value FROM settings WHERE key=?", (key,)
    ).fetchone()
    conn.close()
    return row["value"] if row else default


def save_setting(key, value):
    conn = db()
    conn.execute("""
        INSERT INTO settings(key, value)
        VALUES(?, ?)
        ON CONFLICT(key) DO UPDATE SET value=excluded.value
    """, (key, str(value)))
    conn.commit()
    conn.close()


# ---------------------------------------------------------
# DATABASE INITIALIZATION
# ---------------------------------------------------------

def init_db():
    conn = db()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS businesses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            business_type TEXT DEFAULT 'General Business',
            phone TEXT, email TEXT, address TEXT, website TEXT,
            description TEXT, created_at TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS contacts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            business_id INTEGER, name TEXT NOT NULL, phone TEXT,
            email TEXT, source TEXT, tags TEXT, opt_in INTEGER DEFAULT 0,
            customer_type TEXT DEFAULT 'Lead',
            followup_status TEXT DEFAULT 'Pending',
            next_followup TEXT, customer_notes TEXT,
            last_interaction TEXT, lifetime_value REAL DEFAULT 0,
            created_at TEXT,
            FOREIGN KEY(business_id) REFERENCES businesses(id)
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            business_id INTEGER, contact_id INTEGER, phone TEXT,
            message TEXT, direction TEXT DEFAULT 'Outbound',
            status TEXT DEFAULT 'Logged', created_at TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS campaigns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            business_id INTEGER, name TEXT, message TEXT,
            total_contacts INTEGER DEFAULT 0,
            status TEXT DEFAULT 'Draft', created_at TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY, value TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS ai_business_notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            business_id INTEGER, note TEXT, category TEXT, created_at TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS ai_brain_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            business_id INTEGER, insight TEXT, category TEXT,
            priority TEXT DEFAULT 'Normal', created_at TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS revenue_entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            business_id INTEGER, contact_id INTEGER,
            description TEXT, amount REAL DEFAULT 0,
            entry_type TEXT DEFAULT 'Income',
            entry_date TEXT, created_at TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS customer_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            business_id INTEGER, contact_id INTEGER,
            event_type TEXT, details TEXT, created_at TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS sales_leads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            business_id INTEGER, contact_id INTEGER,
            title TEXT, stage TEXT DEFAULT 'New',
            expected_value REAL DEFAULT 0, notes TEXT,
            created_at TEXT, updated_at TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS wa_api_config (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            business_id INTEGER, phone_number_id TEXT,
            waba_id TEXT, access_token TEXT,
            api_version TEXT DEFAULT 'v22.0', updated_at TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS chatbot_knowledge (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            business_id INTEGER, question TEXT, answer TEXT,
            category TEXT, created_at TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS saas_users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            business_id INTEGER, name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
            role TEXT DEFAULT 'Owner', active INTEGER DEFAULT 1,
            created_at TEXT
        )
    """)

    # Smart Customer Automation additions (safe, additive; old data remains intact)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS automation_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, business_id INTEGER, contact_id INTEGER,
            automation_type TEXT NOT NULL, channel TEXT DEFAULT 'WhatsApp',
            message TEXT, status TEXT DEFAULT 'Queued', result TEXT,
            scheduled_at TEXT, created_at TEXT, updated_at TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS automation_rules (
            id INTEGER PRIMARY KEY AUTOINCREMENT, business_id INTEGER, name TEXT NOT NULL,
            trigger_type TEXT NOT NULL, message_template TEXT NOT NULL,
            enabled INTEGER DEFAULT 1, created_at TEXT, updated_at TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS customer_calls (
            id INTEGER PRIMARY KEY AUTOINCREMENT, business_id INTEGER, contact_id INTEGER,
            call_status TEXT NOT NULL, notes TEXT, followup_at TEXT, created_at TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS payment_receipts (
            id INTEGER PRIMARY KEY AUTOINCREMENT, business_id INTEGER, contact_id INTEGER,
            receipt_no TEXT NOT NULL, description TEXT, amount REAL DEFAULT 0,
            payment_mode TEXT, payment_date TEXT, created_at TEXT
        )
    """)

    # Safe additive migrations for existing message records (preserves old data)
    message_columns = {
        row["name"]
        for row in cur.execute("PRAGMA table_info(messages)").fetchall()
    }
    message_migrations = {
        "meta_message_id": "TEXT",
        "template_name": "TEXT",
        "template_language": "TEXT",
        "api_response": "TEXT",
        "updated_at": "TEXT"
    }
    for column, definition in message_migrations.items():
        if column not in message_columns:
            cur.execute(
                f"ALTER TABLE messages ADD COLUMN {column} {definition}"
            )

    # Safe additive migrations
    contact_columns = {
        row["name"]
        for row in cur.execute("PRAGMA table_info(contacts)").fetchall()
    }

    migrations = {
        "customer_type": "TEXT DEFAULT 'Lead'",
        "followup_status": "TEXT DEFAULT 'Pending'",
        "next_followup": "TEXT",
        "customer_notes": "TEXT",
        "last_interaction": "TEXT",
        "lifetime_value": "REAL DEFAULT 0"
    }

    for column, definition in migrations.items():
        if column not in contact_columns:
            cur.execute(
                f"ALTER TABLE contacts ADD COLUMN {column} {definition}"
            )

    business_count = cur.execute(
        "SELECT COUNT(*) AS c FROM businesses"
    ).fetchone()["c"]

    if business_count == 0:
        cur.execute("""
            INSERT INTO businesses
            (name, business_type, description, created_at)
            VALUES (?, ?, ?, ?)
        """, (
            "CyberBridge Digital Solutions",
            "Cyber Security",
            "Bridging Technology, Security & Digital Trust",
            now()
        ))

    conn.commit()
    conn.close()


# ---------------------------------------------------------
# BUSINESS HELPERS
# ---------------------------------------------------------

def business_options(selected=None):
    conn = db()
    rows = conn.execute(
        "SELECT id, name FROM businesses ORDER BY name"
    ).fetchall()
    conn.close()

    output = ""
    for row in rows:
        selected_attr = (
            "selected" if str(row["id"]) == str(selected) else ""
        )
        output += (
            f'<option value="{row["id"]}" {selected_attr}>'
            f'{esc(row["name"])}</option>'
        )
    return output


def get_default_business_id():
    conn = db()
    row = conn.execute(
        "SELECT id FROM businesses ORDER BY id LIMIT 1"
    ).fetchone()
    conn.close()
    return row["id"] if row else None


def log_event(business_id, contact_id, event_type, details):
    conn = db()
    conn.execute("""
        INSERT INTO customer_events
        (business_id, contact_id, event_type, details, created_at)
        VALUES (?, ?, ?, ?, ?)
    """, (business_id, contact_id, event_type, details, now()))
    conn.commit()
    conn.close()


# ---------------------------------------------------------
# COMMON UI
# ---------------------------------------------------------

def layout(content):
    user = session.get("user")
    user_label = (
        f'{esc(user.get("name"))} ({esc(user.get("role"))})'
        if user else "Not logged in"
    )

    nav = """
    <a href="/">Dashboard</a>
    <a href="/businesses">Businesses</a>
    <a href="/contacts">Contacts / CRM</a>
    <a href="/templates">Templates</a>
    <a href="/campaigns">Campaigns</a>
    <a href="/messages">Messages</a>
    <a href="/import">Import Contacts</a>
    <a href="/ai-brain/">AI Business Brain</a>
    <a href="/customer-360">Customer 360</a>
    <a href="/followup-intelligence">Follow-ups</a>
    <a href="/automation">Smart Automation</a>
    <a href="/revenue-analyzer">Revenue</a>
    <a href="/growth-advisor">Growth Advisor</a>
    <a href="/sales-pipeline">Sales Pipeline</a>
    <a href="/whatsapp-live">WhatsApp Live</a>
    <a href="/business-chatbot">Business Chatbot</a>
    <a href="/reports-analytics">Reports</a>
    <a href="/saas-accounts">SaaS Accounts</a>
    <a href="/logout">Logout</a>
    """

    page = """
    <!doctype html>
    <html>
    <head>
      <meta charset="utf-8">
      <meta name="viewport" content="width=device-width, initial-scale=1">
      <title>CyberBridge WA Suite V2</title>
      <style>
        * { box-sizing: border-box; }
        body {
          margin: 0; background: #f3f6fb; color: #172033;
          font-family: Arial, sans-serif;
        }
        header { background: #101d35; color: white; padding: 18px 24px; }
        header h2 { margin: 0 0 5px; }
        .sub { color: #c6d2e5; font-size: 13px; }
        .user { float: right; font-size: 12px; color: #d9e4f5; }
        nav {
          background: #192b4b; padding: 12px 18px;
          display: flex; flex-wrap: wrap; gap: 8px;
        }
        nav a {
          color: white; text-decoration: none; padding: 8px 10px;
          background: #263d63; border-radius: 6px; font-size: 12px;
        }
        nav a:hover { background: #385783; }
        main { padding: 22px; max-width: 1500px; margin: auto; }
        .card {
          background: white; padding: 18px; border-radius: 12px;
          margin-bottom: 18px; box-shadow: 0 2px 9px #17203310;
          overflow-x: auto;
        }
        .grid {
          display: grid;
          grid-template-columns: repeat(auto-fit,minmax(180px,1fr));
          gap: 14px;
        }
        .metric {
          background: white; padding: 18px; border-radius: 12px;
          box-shadow: 0 2px 9px #17203310;
        }
        .metric strong {
          display: block; font-size: 26px; margin-top: 8px;
          color: #1456a0;
        }
        input, select, textarea {
          width: 100%; padding: 10px; border: 1px solid #cbd5e1;
          border-radius: 7px; margin: 5px 0 12px; background: white;
        }
        textarea { min-height: 90px; }
        label { font-size: 13px; font-weight: bold; }
        button, .btn {
          display: inline-block; background: #1559a5; color: white;
          border: 0; border-radius: 7px; padding: 10px 15px;
          cursor: pointer; text-decoration: none;
        }
        button:hover, .btn:hover { background: #0d427d; }
        table {
          border-collapse: collapse; width: 100%; min-width: 650px;
          font-size: 13px;
        }
        th, td {
          border-bottom: 1px solid #e5eaf1; padding: 10px;
          text-align: left;
        }
        th { background: #eef3f9; }
        .muted { color: #64748b; font-size: 12px; }
        .flash {
          background: #fff4d6; border: 1px solid #f1d48b;
          padding: 11px; border-radius: 7px; margin-bottom: 12px;
        }
        footer {
          text-align: center; color: #64748b; padding: 22px;
          font-size: 12px;
        }
        @media(max-width:700px) {
          main { padding: 12px; }
          header { padding: 15px; }
          .user { float: none; display: block; margin-top: 8px; }
        }
      </style>
    </head>
    <body>
      <header>
        <span class="user">""" + user_label + """</span>
        <h2>CyberBridge WA Suite V2 + AI Business Brain • Smart Automation V3</h2>
        <div class="sub">Universal Business Automation • Marathi + English</div>
      </header>
      <nav>""" + nav + """
      </nav>
      <main>
        {% with messages = get_flashed_messages() %}
          {% if messages %}
            {% for message in messages %}
              <div class="flash">{{ message }}</div>
            {% endfor %}
          {% endif %}
        {% endwith %}
        """ + content + """
      </main>
      <footer>
        CyberBridge Digital Solutions Pune • Bridging Technology, Security & Digital Trust
      </footer>
    </body>
    </html>
    """
    return render_template_string(page)


def table(rows, cols):
    if not rows:
        return "<p class='muted'>No records available.</p>"

    output = "<table><thead><tr>"
    for col in cols:
        output += f"<th>{esc(col)}</th>"
    output += "</tr></thead><tbody>"

    for row in rows:
        output += "<tr>"
        for col in cols:
            try:
                value = row[col]
            except (KeyError, IndexError):
                value = ""
            output += f"<td>{esc(value)}</td>"
        output += "</tr>"

    return output + "</tbody></table>"


# ---------------------------------------------------------
# DASHBOARD
# ---------------------------------------------------------

@app.route("/")
def home():
    conn = db()
    metrics = {}

    queries = {
        "Businesses": "SELECT COUNT(*) c FROM businesses",
        "Contacts": "SELECT COUNT(*) c FROM contacts",
        "WhatsApp Opt-in": "SELECT COUNT(*) c FROM contacts WHERE opt_in=1",
        "Messages": "SELECT COUNT(*) c FROM messages",
        "Campaigns": "SELECT COUNT(*) c FROM campaigns",
        "Sales Leads": "SELECT COUNT(*) c FROM sales_leads"
    }

    for label, query in queries.items():
        metrics[label] = conn.execute(query).fetchone()["c"]

    recent = conn.execute("""
        SELECT phone, message, direction, status, created_at
        FROM messages ORDER BY id DESC LIMIT 10
    """).fetchall()
    conn.close()

    cards = "".join(
        f'<div class="metric"><span class="muted">{esc(k)}</span>'
        f'<strong>{v}</strong></div>'
        for k, v in metrics.items()
    )

    content = f"""
    <h2>Business Dashboard</h2>
    <p class="muted">Universal CRM, WhatsApp Automation, Sales Intelligence and Business Analytics.</p>
    <div class="grid">{cards}</div>
    <div class="card"><h3>Recent Messages</h3>
    {table(recent, ["phone", "message", "direction", "status", "created_at"])}</div>
    <div class="card">
      <h3>Quick Actions</h3>
      <a class="btn" href="/contacts">Add Contact</a>
      <a class="btn" href="/campaigns">Create Campaign</a>
      <a class="btn" href="/whatsapp-live">WhatsApp Setup</a>
      <a class="btn" href="/ai-brain/">AI Business Brain</a>
    </div>
    """
    return layout(content)


# ---------------------------------------------------------
# BUSINESSES
# ---------------------------------------------------------

@app.route("/businesses", methods=["GET", "POST"])
def businesses():
    conn = db()

    if request.method == "POST":
        data = {
            "name": request.form.get("name", "").strip(),
            "business_type": request.form.get("business_type", "General Business"),
            "phone": request.form.get("phone", "").strip(),
            "email": request.form.get("email", "").strip(),
            "address": request.form.get("address", "").strip(),
            "website": request.form.get("website", "").strip(),
            "description": request.form.get("description", "").strip()
        }

        if not data["name"]:
            flash("Business name is required.")
        else:
            conn.execute("""
                INSERT INTO businesses
                (name, business_type, phone, email, address,
                 website, description, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                data["name"], data["business_type"], data["phone"],
                data["email"], data["address"], data["website"],
                data["description"], now()
            ))
            conn.commit()
            flash("Business profile added successfully.")

    rows = conn.execute("""
        SELECT id, name, business_type, phone, email, website, created_at
        FROM businesses ORDER BY id DESC
    """).fetchall()
    conn.close()

    options = "".join(
        f'<option value="{esc(x)}">{esc(x)}</option>'
        for x in BUSINESS_TYPES
    )

    content = f"""
    <h2>Business Management</h2>
    <div class="card"><h3>Add Business Profile</h3>
      <form method="post">
        <label>Business Name</label><input name="name" required>
        <label>Business Type</label><select name="business_type">{options}</select>
        <label>Phone</label><input name="phone">
        <label>Email</label><input name="email" type="email">
        <label>Address</label><input name="address">
        <label>Website</label><input name="website">
        <label>Business Description</label><textarea name="description"></textarea>
        <button type="submit">Save Business</button>
      </form>
    </div>
    <div class="card"><h3>Business Directory</h3>
    {table(rows, ["id", "name", "business_type", "phone", "email", "website", "created_at"])}</div>
    """
    return layout(content)


# ---------------------------------------------------------
# CONTACTS / CRM
# ---------------------------------------------------------

@app.route("/contacts", methods=["GET", "POST"])
def contacts():
    conn = db()

    if request.method == "POST":
        business_id = request.form.get("business_id") or get_default_business_id()
        name = request.form.get("name", "").strip()
        phone = normalize_whatsapp_number(request.form.get("phone", ""))
        email = request.form.get("email", "").strip()
        source = request.form.get("source", "").strip()
        tags = request.form.get("tags", "").strip()
        opt_in = 1 if request.form.get("opt_in") == "on" else 0

        if not name:
            flash("Contact name is required.")
        else:
            conn.execute("""
                INSERT INTO contacts
                (business_id, name, phone, email, source, tags,
                 opt_in, customer_type, followup_status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'Lead', 'Pending', ?)
            """, (
                business_id, name, phone, email, source,
                tags, opt_in, now()
            ))
            conn.commit()
            flash("Contact added successfully.")

    rows = conn.execute("""
        SELECT c.id, b.name AS business, c.name, c.phone,
               c.email, c.source, c.tags, c.opt_in, c.customer_type,
               c.followup_status, c.created_at
        FROM contacts c LEFT JOIN businesses b ON b.id=c.business_id
        ORDER BY c.id DESC LIMIT 500
    """).fetchall()

    businesses_list = conn.execute(
        "SELECT id, name FROM businesses ORDER BY name"
    ).fetchall()
    conn.close()

    options = "".join(
        f'<option value="{r["id"]}">{esc(r["name"])}</option>'
        for r in businesses_list
    )

    content = f"""
    <h2>Contacts / CRM</h2>
    <div class="card"><h3>Add New Contact</h3>
      <form method="post">
        <label>Business</label><select name="business_id">{options}</select>
        <label>Customer Name</label><input name="name" required>
        <label>WhatsApp Number</label><input name="phone" placeholder="10 digit mobile number">
        <label>Email</label><input name="email" type="email">
        <label>Lead Source</label><input name="source" placeholder="Website / Referral / Walk-in">
        <label>Tags</label><input name="tags" placeholder="New, Interested, VIP">
        <label><input type="checkbox" name="opt_in" style="width:auto">
        Customer has provided WhatsApp opt-in consent</label>
        <br><button type="submit">Save Contact</button>
      </form>
    </div>
    <div class="card"><h3>Contact Directory</h3>
    {table(rows, ["id", "business", "name", "phone", "email", "source", "tags", "opt_in", "customer_type", "followup_status", "created_at"])}</div>
    """
    return layout(content)


# ---------------------------------------------------------
# MESSAGE TEMPLATES
# ---------------------------------------------------------

@app.route("/templates", methods=["GET", "POST"])
def templates():
    if request.method == "POST":
        keyword = request.form.get("keyword", "").strip().lower()
        message = request.form.get("message", "").strip()

        if keyword and message:
            save_setting("template_" + keyword, message)
            flash("Template saved successfully.")
        else:
            flash("Keyword and message are required.")

    conn = db()
    rows = conn.execute("""
        SELECT key, value FROM settings
        WHERE key LIKE 'template_%' ORDER BY key
    """).fetchall()
    conn.close()

    content = f"""
    <h2>WhatsApp Message Templates</h2>
    <div class="card"><form method="post">
      <label>Keyword</label><input name="keyword" required>
      <label>Template Message</label><textarea name="message" required></textarea>
      <button type="submit">Save Template</button>
    </form></div>
    <div class="card"><h3>Saved Templates</h3>
    {table(rows, ["key", "value"])}</div>
    <div class="card"><a class="btn" href="/test-reply">Test Auto Reply</a></div>
    """
    return layout(content)


# ---------------------------------------------------------
# TEST AUTO REPLY
# ---------------------------------------------------------

@app.route("/test-reply", methods=["GET", "POST"])
def test_reply():
    reply = ""

    if request.method == "POST":
        incoming = request.form.get("message", "").strip()
        keyword = incoming.lower()

        conn = db()
        templates_list = conn.execute("""
            SELECT key, value FROM settings WHERE key LIKE 'template_%'
        """).fetchall()

        for row in templates_list:
            template_keyword = row["key"][9:].lower()
            if template_keyword and template_keyword in keyword:
                reply = row["value"]
                break

        conn.close()

        if not reply:
            if any(x in keyword for x in ["hello", "hi", "नमस्कार", "हॅलो"]):
                reply = get_setting(
                    "template_greeting",
                    "नमस्कार! CyberBridge शी संपर्क साधल्याबद्दल धन्यवाद."
                )
            elif any(x in keyword for x in ["price", "किंमत", "charges", "दर"]):
                reply = get_setting(
                    "template_price",
                    "कृपया तुम्हाला कोणत्या सेवेसाठी किंमत हवी आहे ते कळवा."
                )
            else:
                reply = get_setting(
                    "template_default",
                    "धन्यवाद! आमची टीम लवकरच तुमच्याशी संपर्क साधेल."
                )

        business_id = get_default_business_id()
        conn = db()
        conn.execute("""
            INSERT INTO messages
            (business_id, phone, message, direction, status, created_at)
            VALUES (?, '', ?, 'Inbound', 'Test', ?)
        """, (business_id, incoming, now()))
        conn.execute("""
            INSERT INTO messages
            (business_id, phone, message, direction, status, created_at)
            VALUES (?, '', ?, 'Outbound', 'Test Reply', ?)
        """, (business_id, reply, now()))
        conn.commit()
        conn.close()

    content = f"""
    <h2>Test Auto Reply</h2>
    <div class="card"><form method="post">
      <label>Customer Message</label><textarea name="message" required></textarea>
      <button type="submit">Generate Reply</button>
    </form></div>
    <div class="card"><h3>Generated Reply</h3>
    <p>{esc(reply) if reply else "Enter a message to test the reply engine."}</p></div>
    """
    return layout(content)


# ---------------------------------------------------------
# CAMPAIGNS - DEMO LOGGING ONLY
# ---------------------------------------------------------

@app.route("/campaigns", methods=["GET", "POST"])
def campaigns():
    import requests

    conn = db()

    if request.method == "POST":
        business_id = request.form.get("business_id") or get_default_business_id()
        name = request.form.get("name", "").strip()
        template_name = request.form.get("template_name", "").strip()
        template_language = request.form.get("template_language", "en_US").strip() or "en_US"
        raw_params = request.form.get("template_params", "").strip()
        params = [x.strip() for x in raw_params.splitlines() if x.strip()]
        live_confirm = request.form.get("live_confirm") == "yes"

        if not name or not template_name:
            flash("Campaign name and Meta-approved template name are required.")
        elif not live_confirm:
            flash("Tick the live-send confirmation checkbox before launching.")
        else:
            config = conn.execute("""
                SELECT * FROM wa_api_config
                WHERE business_id=? ORDER BY id DESC LIMIT 1
            """, (business_id,)).fetchone()

            recipients = conn.execute("""
                SELECT id, name, phone FROM contacts
                WHERE business_id=? AND opt_in=1 AND phone IS NOT NULL AND phone!=''
            """, (business_id,)).fetchall()

            if not config or not config["access_token"] or not config["phone_number_id"]:
                flash("Configure WhatsApp Cloud API for this Business in WhatsApp Live first.")
            elif not recipients:
                flash("No contacts with WhatsApp opt-in and phone number were found.")
            else:
                version = config["api_version"] or "v22.0"
                api_url = f"https://graph.facebook.com/{version}/{config['phone_number_id']}/messages"
                headers = {
                    "Authorization": f"Bearer {config['access_token']}",
                    "Content-Type": "application/json"
                }

                conn.execute("""
                    INSERT INTO campaigns
                    (business_id, name, message, total_contacts, status, created_at)
                    VALUES (?, ?, ?, ?, 'Sending', ?)
                """, (business_id, name, f"Meta Template: {template_name} ({template_language})",
                      len(recipients), now()))
                campaign_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
                conn.commit()

                accepted_count = 0
                failed_count = 0
                for recipient in recipients:
                    phone = normalize_whatsapp_number(recipient["phone"])
                    payload = {
                        "messaging_product": "whatsapp",
                        "recipient_type": "individual",
                        "to": phone,
                        "type": "template",
                        "template": {
                            "name": template_name,
                            "language": {"code": template_language}
                        }
                    }
                    if params:
                        payload["template"]["components"] = [{
                            "type": "body",
                            "parameters": [{"type": "text", "text": value} for value in params]
                        }]

                    log_text = f"Campaign #{campaign_id} | Template: {template_name} | Language: {template_language}"
                    try:
                        response = requests.post(api_url, headers=headers, json=payload, timeout=30)
                        try:
                            api_result = response.json()
                        except ValueError:
                            api_result = {"response": response.text}

                        meta_id = ""
                        if response.status_code in (200, 201):
                            messages_result = api_result.get("messages") or []
                            if messages_result:
                                meta_id = messages_result[0].get("id", "")
                            status = "Accepted - awaiting webhook"
                            accepted_count += 1
                        else:
                            status = "Failed: " + str(api_result)[:300]
                            failed_count += 1

                        conn.execute("""
                            INSERT INTO messages
                            (business_id, contact_id, phone, message, direction, status,
                             created_at, meta_message_id, template_name, template_language,
                             api_response, updated_at)
                            VALUES (?, ?, ?, ?, 'Outbound', ?, ?, ?, ?, ?, ?, ?)
                        """, (
                            business_id, recipient["id"], phone, log_text, status, now(),
                            meta_id, template_name, template_language,
                            json.dumps(api_result, ensure_ascii=False)[:4000], now()
                        ))
                        conn.commit()
                    except requests.RequestException as exc:
                        failed_count += 1
                        conn.execute("""
                            INSERT INTO messages
                            (business_id, contact_id, phone, message, direction, status, created_at,
                             template_name, template_language, api_response, updated_at)
                            VALUES (?, ?, ?, ?, 'Outbound', 'Connection Failed', ?, ?, ?, ?, ?)
                        """, (
                            business_id, recipient["id"], phone, log_text, now(),
                            template_name, template_language, str(exc)[:1000], now()
                        ))
                        conn.commit()

                final_status = "Completed" if failed_count == 0 else "Completed with errors"
                conn.execute("UPDATE campaigns SET status=? WHERE id=?", (final_status, campaign_id))
                conn.commit()
                flash(
                    f"Campaign #{campaign_id}: Meta accepted {accepted_count} messages; "
                    f"{failed_count} failed. Delivery/read status is updated by webhook."
                )

    rows = conn.execute("""
        SELECT c.id, b.name AS business, c.name, c.total_contacts,
               c.status, c.created_at
        FROM campaigns c LEFT JOIN businesses b ON b.id=c.business_id
        ORDER BY c.id DESC
    """).fetchall()

    businesses_list = conn.execute(
        "SELECT id, name FROM businesses ORDER BY name"
    ).fetchall()
    conn.close()

    options = "".join(
        f'<option value="{r["id"]}">{esc(r["name"])}</option>'
        for r in businesses_list
    )

    content = f"""
    <h2>Campaign Manager — Live Template Messaging</h2>
    <div class="card"><h3>Create & Send Campaign</h3>
      <p class="muted">Sends a Meta-approved WhatsApp template to contacts marked as opted-in for the selected business. This action sends real messages and may incur Meta charges. Confirm the template name, language and parameter order in WhatsApp Manager first. Do not send unsolicited messages.</p>
      <form method="post">
        <label>Business</label><select name="business_id" required>{options}</select>
        <label>Campaign Name</label><input name="name" required>
        <label>Exact Meta-approved Template Name</label><input name="template_name" required>
        <label>Template Language Code</label><input name="template_language" value="en_US" required>
        <label>Body Parameters (one value per line, in approved template order)</label><textarea name="template_params"></textarea>
        <label><input type="checkbox" name="live_confirm" value="yes" style="width:auto" required>
          I confirm this is an approved template and recipients have opted in. Send live messages now.</label>
        <br><button type="submit">Launch Live Campaign</button>
      </form>
    </div>
    <div class="card"><h3>Campaign History</h3>
    {table(rows, ["id", "business", "name", "total_contacts", "status", "created_at"])}</div>
    """
    return layout(content)


# ---------------------------------------------------------
# MESSAGE HISTORY
# ---------------------------------------------------------

@app.route("/messages")
def messages():
    conn = db()
    rows = conn.execute("""
        SELECT m.id, b.name AS business, m.phone, m.message,
               m.direction, m.status, m.created_at
        FROM messages m LEFT JOIN businesses b ON b.id=m.business_id
        ORDER BY m.id DESC LIMIT 500
    """).fetchall()
    conn.close()

    content = f"""
    <h2>Message History</h2>
    <div class="card"><a class="btn" href="/export-messages">Export CSV</a></div>
    <div class="card">{table(rows, ["id", "business", "phone", "message", "direction", "status", "created_at"])}</div>
    """
    return layout(content)


# ---------------------------------------------------------
# CSV IMPORT
# ---------------------------------------------------------

@app.route("/import", methods=["GET", "POST"])
def import_csv():
    imported = 0
    errors = []

    if request.method == "POST":
        file = request.files.get("file")
        business_id = request.form.get("business_id") or get_default_business_id()

        if not file or not file.filename:
            flash("Please select a CSV file.")
        else:
            conn = None
            try:
                stream = io.StringIO(
                    file.stream.read().decode("utf-8-sig"),
                    newline=None
                )
                reader = csv.DictReader(stream)
                conn = db()

                for index, row in enumerate(reader, start=2):
                    name = (row.get("name") or row.get("Name") or "").strip()
                    phone = normalize_whatsapp_number(
                        row.get("phone") or row.get("Phone") or ""
                    )
                    email = (row.get("email") or row.get("Email") or "").strip()
                    source = (row.get("source") or row.get("Source") or "CSV Import").strip()
                    tags = (row.get("tags") or row.get("Tags") or "").strip()

                    if not name:
                        errors.append(f"Row {index}: missing name")
                        continue

                    opt_value = str(
                        row.get("opt_in") or row.get("OptIn") or "0"
                    ).strip().lower()
                    opt_in = 1 if opt_value in (
                        "1", "yes", "true", "y", "होय"
                    ) else 0

                    conn.execute("""
                        INSERT INTO contacts
                        (business_id, name, phone, email, source, tags,
                         opt_in, customer_type, followup_status, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, 'Lead', 'Pending', ?)
                    """, (
                        business_id, name, phone, email,
                        source, tags, opt_in, now()
                    ))
                    imported += 1

                conn.commit()
                flash(f"CSV import completed. Imported: {imported}")

            except Exception as exc:
                if conn:
                    conn.rollback()
                flash("CSV import failed: " + str(exc))
            finally:
                if conn:
                    conn.close()

    conn = db()
    businesses_list = conn.execute(
        "SELECT id, name FROM businesses ORDER BY name"
    ).fetchall()
    conn.close()

    options = "".join(
        f'<option value="{r["id"]}">{esc(r["name"])}</option>'
        for r in businesses_list
    )
    error_html = "".join(f"<li>{esc(error)}</li>" for error in errors)

    content = f"""
    <h2>Import Contacts from CSV</h2>
    <div class="card"><form method="post" enctype="multipart/form-data">
      <label>Business</label><select name="business_id">{options}</select>
      <label>CSV File</label><input type="file" name="file" accept=".csv" required>
      <button type="submit">Import Contacts</button>
    </form>
    <p class="muted">Supported columns: name, phone, email, source, tags, opt_in. Only import contacts who have actually consented to WhatsApp communication.</p>
    <a class="btn" href="/sample.csv">Download Sample CSV</a></div>
    <div class="card"><h3>Import Errors</h3><ul>{error_html}</ul></div>
    """
    return layout(content)


@app.route("/sample.csv")
def sample_csv():
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["name", "phone", "email", "source", "tags", "opt_in"])
    writer.writerow([
        "Sample Customer", "9876543210",
        "customer@example.com", "Website", "New Lead", "no"
    ])
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition":
                 "attachment; filename=cyberbridge_contacts_sample.csv"}
    )


# ---------------------------------------------------------
# CSV EXPORTS
# ---------------------------------------------------------

@app.route("/export-messages")
def export_messages():
    conn = db()
    rows = conn.execute("""
        SELECT id, business_id, contact_id, phone, message,
               direction, status, created_at
        FROM messages ORDER BY id DESC
    """).fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "id", "business_id", "contact_id", "phone",
        "message", "direction", "status", "created_at"
    ])
    for row in rows:
        writer.writerow([row[key] for key in row.keys()])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition":
                 "attachment; filename=cyberbridge_messages.csv"}
    )


@app.route("/export-revenue")
def export_revenue():
    conn = db()
    rows = conn.execute("""
        SELECT id, business_id, contact_id, description,
               amount, entry_type, entry_date, created_at
        FROM revenue_entries ORDER BY id DESC
    """).fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "id", "business_id", "contact_id", "description",
        "amount", "entry_type", "entry_date", "created_at"
    ])
    for row in rows:
        writer.writerow([row[key] for key in row.keys()])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition":
                 "attachment; filename=cyberbridge_revenue.csv"}
    )


# ---------------------------------------------------------
# SETUP GUIDE
# ---------------------------------------------------------

@app.route("/setup")
def setup():
    content = """
    <h2>WhatsApp Cloud API Setup</h2>
    <div class="card">
      <h3>Meta Developer Configuration</h3>
      <ol>
        <li>Create or open your Meta Developer App.</li>
        <li>Add the WhatsApp product.</li>
        <li>Connect your WhatsApp Business Account.</li>
        <li>Obtain the Phone Number ID.</li>
        <li>Generate a secure access token.</li>
        <li>Configure the credentials in WhatsApp Live settings.</li>
      </ol>
      <p>Never share your permanent access token publicly or commit it to GitHub. Use environment secrets for production credentials.</p>
      <a class="btn" href="/whatsapp-live">Open WhatsApp Live Setup</a>
    </div>
    """
    return layout(content)


# ---------------------------------------------------------
# AI BUSINESS BRAIN
# ---------------------------------------------------------

def ai_stats(business_id=None):
    conn = db()

    if business_id:
        contacts = conn.execute(
            "SELECT COUNT(*) c FROM contacts WHERE business_id=?",
            (business_id,)
        ).fetchone()["c"]
        opted_in = conn.execute(
            "SELECT COUNT(*) c FROM contacts WHERE business_id=? AND opt_in=1",
            (business_id,)
        ).fetchone()["c"]
        revenue = conn.execute(
            "SELECT COALESCE(SUM(amount),0) total FROM revenue_entries WHERE business_id=? AND entry_type='Income'",
            (business_id,)
        ).fetchone()["total"]
        expenses = conn.execute(
            "SELECT COALESCE(SUM(amount),0) total FROM revenue_entries WHERE business_id=? AND entry_type='Expense'",
            (business_id,)
        ).fetchone()["total"]
        leads = conn.execute(
            "SELECT COUNT(*) c FROM sales_leads WHERE business_id=?",
            (business_id,)
        ).fetchone()["c"]
        pending = conn.execute(
            "SELECT COUNT(*) c FROM contacts WHERE business_id=? AND followup_status='Pending'",
            (business_id,)
        ).fetchone()["c"]
    else:
        contacts = conn.execute("SELECT COUNT(*) c FROM contacts").fetchone()["c"]
        opted_in = conn.execute("SELECT COUNT(*) c FROM contacts WHERE opt_in=1").fetchone()["c"]
        revenue = conn.execute(
            "SELECT COALESCE(SUM(amount),0) total FROM revenue_entries WHERE entry_type='Income'"
        ).fetchone()["total"]
        expenses = conn.execute(
            "SELECT COALESCE(SUM(amount),0) total FROM revenue_entries WHERE entry_type='Expense'"
        ).fetchone()["total"]
        leads = conn.execute("SELECT COUNT(*) c FROM sales_leads").fetchone()["c"]
        pending = conn.execute(
            "SELECT COUNT(*) c FROM contacts WHERE followup_status='Pending'"
        ).fetchone()["c"]

    conn.close()

    return {
        "contacts": contacts,
        "opted_in": opted_in,
        "revenue": float(revenue or 0),
        "expenses": float(expenses or 0),
        "profit": float(revenue or 0) - float(expenses or 0),
        "leads": leads,
        "pending_followups": pending
    }


def insight_list(business_id=None):
    stats = ai_stats(business_id)
    insights = []

    if stats["contacts"] == 0:
        insights.append({
            "category": "CRM", "priority": "High",
            "insight": "No contacts found. Start building your customer database."
        })

    if stats["contacts"] > 0:
        consent_ratio = stats["opted_in"] / stats["contacts"] * 100
        if consent_ratio < 30:
            insights.append({
                "category": "WhatsApp", "priority": "Medium",
                "insight": (
                    f"Only {consent_ratio:.1f}% contacts have WhatsApp opt-in. "
                    "Improve consent collection before sending campaigns."
                )
            })

    if stats["pending_followups"] > 0:
        insights.append({
            "category": "Sales", "priority": "High",
            "insight": (
                f"{stats['pending_followups']} follow-ups are pending. "
                "Contact interested customers."
            )
        })

    if stats["leads"] == 0:
        insights.append({
            "category": "Growth", "priority": "Medium",
            "insight": "Create sales leads to monitor your sales pipeline."
        })

    if stats["revenue"] == 0:
        insights.append({
            "category": "Finance", "priority": "Medium",
            "insight": "No income entries found. Start recording business revenue."
        })

    if stats["profit"] < 0:
        insights.append({
            "category": "Finance", "priority": "High",
            "insight": "Recorded expenses are higher than recorded income."
        })

    if not insights:
        insights.append({
            "category": "General", "priority": "Normal",
            "insight": "Business data is available. Continue tracking sales and customer activity."
        })

    return insights


@app.route("/ai-brain/")
def ai_dashboard():
    stats = ai_stats()
    insights = insight_list()

    conn = db()
    existing = conn.execute(
        "SELECT COUNT(*) c FROM ai_brain_logs"
    ).fetchone()["c"]

    if existing == 0:
        for item in insights:
            conn.execute("""
                INSERT INTO ai_brain_logs
                (business_id, insight, category, priority, created_at)
                VALUES (?, ?, ?, ?, ?)
            """, (
                None, item["insight"], item["category"],
                item["priority"], now()
            ))
        conn.commit()

    logs = conn.execute("""
        SELECT category, insight, priority, created_at
        FROM ai_brain_logs ORDER BY id DESC LIMIT 50
    """).fetchall()
    conn.close()

    cards = "".join(
        f'<div class="metric"><span class="muted">{esc(k.replace("_", " ").title())}</span>'
        f'<strong>{v:,.2f}</strong></div>'
        for k, v in stats.items()
    )

    insight_html = "".join(
        f'<div class="card"><b>{esc(x["category"])}</b>'
        f'<span class="muted"> | Priority: {esc(x["priority"])}</span>'
        f'<p>{esc(x["insight"])}</p></div>'
        for x in insights
    )

    content = f"""
    <h2>AI Business Brain</h2>
    <p class="muted">Rule-based business intelligence and automated recommendations. This prototype does not claim to be a trained AI model.</p>
    <div class="grid">{cards}</div>
    <h3>Business Insights</h3>{insight_html}
    <div class="card"><h3>Historical Insight Logs</h3>
    {table(logs, ["category", "insight", "priority", "created_at"])}</div>
    """
    return layout(content)


# ---------------------------------------------------------
# CUSTOMER 360
# ---------------------------------------------------------

@app.route("/customer-360", methods=["GET", "POST"])
def customer_360():
    conn = db()

    if request.method == "POST":
        contact_id = request.form.get("contact_id")
        customer_type = request.form.get("customer_type", "Lead")
        followup_status = request.form.get("followup_status", "Pending")
        customer_notes = request.form.get("customer_notes", "").strip()

        try:
            lifetime_value = float(request.form.get("lifetime_value", "0") or 0)
        except ValueError:
            lifetime_value = 0

        contact = conn.execute(
            "SELECT business_id FROM contacts WHERE id=?",
            (contact_id,)
        ).fetchone()

        if contact:
            conn.execute("""
                UPDATE contacts SET customer_type=?, followup_status=?,
                customer_notes=?, lifetime_value=?, last_interaction=?
                WHERE id=?
            """, (
                customer_type, followup_status, customer_notes,
                lifetime_value, now(), contact_id
            ))
            conn.execute("""
                INSERT INTO customer_events
                (business_id, contact_id, event_type, details, created_at)
                VALUES (?, ?, ?, ?, ?)
            """, (
                contact["business_id"], contact_id,
                "Profile Updated", customer_notes, now()
            ))
            conn.commit()
            flash("Customer profile updated.")
        else:
            flash("Contact not found.")

    contacts_list = conn.execute("""
        SELECT id, name, phone, email, customer_type,
               followup_status, lifetime_value, customer_notes
        FROM contacts ORDER BY id DESC
    """).fetchall()

    events = conn.execute("""
        SELECT e.id, c.name AS customer, e.event_type, e.details, e.created_at
        FROM customer_events e LEFT JOIN contacts c ON c.id=e.contact_id
        ORDER BY e.id DESC LIMIT 100
    """).fetchall()
    conn.close()

    options = "".join(
        f'<option value="{r["id"]}">{esc(r["name"])} - {esc(r["phone"])}</option>'
        for r in contacts_list
    )

    content = f"""
    <h2>Customer 360</h2>
    <p class="muted">Customer profile, relationship status, lifetime value and activity history.</p>
    <div class="card"><h3>Update Customer Profile</h3>
      <form method="post">
        <label>Select Customer</label><select name="contact_id" required>{options}</select>
        <label>Customer Type</label>
        <select name="customer_type">
          <option>Lead</option><option>Prospect</option><option>Customer</option>
          <option>VIP</option><option>Inactive</option>
        </select>
        <label>Follow-up Status</label>
        <select name="followup_status">
          <option>Pending</option><option>Contacted</option><option>Interested</option>
          <option>Converted</option><option>Not Interested</option>
        </select>
        <label>Lifetime Value (₹)</label><input type="number" step="0.01" name="lifetime_value" value="0">
        <label>Customer Notes</label><textarea name="customer_notes"></textarea>
        <button type="submit">Update Profile</button>
      </form>
    </div>
    <div class="card"><h3>Customer Directory</h3>
    {table(contacts_list, ["id", "name", "phone", "email", "customer_type", "followup_status", "lifetime_value", "customer_notes"])}</div>
    <div class="card"><h3>Customer Activity Timeline</h3>
    {table(events, ["id", "customer", "event_type", "details", "created_at"])}</div>
    """
    return layout(content)


# ---------------------------------------------------------
# FOLLOW-UP INTELLIGENCE
# ---------------------------------------------------------

@app.route("/followup-intelligence", methods=["GET", "POST"])
def followup_intelligence():
    conn = db()

    if request.method == "POST":
        contact_id = request.form.get("contact_id")
        status = request.form.get("status", "Pending")
        followup_date = request.form.get("next_followup", "").strip()
        note = request.form.get("note", "").strip()

        contact = conn.execute(
            "SELECT business_id FROM contacts WHERE id=?",
            (contact_id,)
        ).fetchone()

        if contact:
            conn.execute("""
                UPDATE contacts SET followup_status=?, next_followup=?,
                last_interaction=? WHERE id=?
            """, (status, followup_date, now(), contact_id))
            conn.execute("""
                INSERT INTO customer_events
                (business_id, contact_id, event_type, details, created_at)
                VALUES (?, ?, ?, ?, ?)
            """, (
                contact["business_id"], contact_id,
                "Follow-up Updated", note or status, now()
            ))
            conn.commit()
            flash("Follow-up updated successfully.")
        else:
            flash("Contact not found.")

    contacts_list = conn.execute(
        "SELECT id, name, phone FROM contacts ORDER BY name"
    ).fetchall()

    followups = conn.execute("""
        SELECT id, name, phone, followup_status, next_followup, last_interaction
        FROM contacts
        ORDER BY CASE WHEN next_followup IS NULL OR next_followup='' THEN 1 ELSE 0 END,
        next_followup ASC
    """).fetchall()
    conn.close()

    options = "".join(
        f'<option value="{r["id"]}">{esc(r["name"])} ({esc(r["phone"])})</option>'
        for r in contacts_list
    )

    content = f"""
    <h2>Follow-up Intelligence</h2>
    <div class="card"><h3>Schedule / Update Follow-up</h3>
      <form method="post">
        <label>Customer</label><select name="contact_id" required>{options}</select>
        <label>Follow-up Status</label>
        <select name="status">
          <option>Pending</option><option>Contacted</option><option>Interested</option>
          <option>Converted</option><option>Not Interested</option>
        </select>
        <label>Next Follow-up Date</label><input type="date" name="next_followup">
        <label>Notes</label><textarea name="note"></textarea>
        <button type="submit">Save Follow-up</button>
      </form>
    </div>
    <div class="card"><h3>Follow-up Schedule</h3>
    {table(followups, ["id", "name", "phone", "followup_status", "next_followup", "last_interaction"])}</div>
    """
    return layout(content)


# ---------------------------------------------------------
# REVENUE ANALYZER
# ---------------------------------------------------------

@app.route("/revenue-analyzer", methods=["GET", "POST"])
def revenue_analyzer():
    conn = db()

    if request.method == "POST":
        business_id = request.form.get("business_id") or get_default_business_id()
        contact_id = request.form.get("contact_id") or None
        description = request.form.get("description", "").strip()
        entry_type = request.form.get("entry_type", "Income")
        entry_date = request.form.get("entry_date") or datetime.date.today().isoformat()

        try:
            amount = float(request.form.get("amount", "0"))
        except ValueError:
            amount = -1

        if description and amount >= 0 and entry_type in ("Income", "Expense"):
            conn.execute("""
                INSERT INTO revenue_entries
                (business_id, contact_id, description, amount,
                 entry_type, entry_date, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                business_id, contact_id, description,
                amount, entry_type, entry_date, now()
            ))
            conn.commit()
            flash("Financial entry saved.")
        else:
            flash("Enter a valid description and amount.")

    income = conn.execute("""
        SELECT COALESCE(SUM(amount),0) total FROM revenue_entries
        WHERE entry_type='Income'
    """).fetchone()["total"]

    expenses = conn.execute("""
        SELECT COALESCE(SUM(amount),0) total FROM revenue_entries
        WHERE entry_type='Expense'
    """).fetchone()["total"]

    entries = conn.execute("""
        SELECT r.id, b.name AS business, r.description, r.amount,
               r.entry_type, r.entry_date
        FROM revenue_entries r LEFT JOIN businesses b ON b.id=r.business_id
        ORDER BY r.id DESC LIMIT 300
    """).fetchall()

    businesses_list = conn.execute(
        "SELECT id, name FROM businesses ORDER BY name"
    ).fetchall()
    contacts_list = conn.execute(
        "SELECT id, name FROM contacts ORDER BY name"
    ).fetchall()
    conn.close()

    business_select = "".join(
        f'<option value="{r["id"]}">{esc(r["name"])}</option>'
        for r in businesses_list
    )
    contact_select = '<option value="">No linked contact</option>' + "".join(
        f'<option value="{r["id"]}">{esc(r["name"])}</option>'
        for r in contacts_list
    )
    profit = float(income or 0) - float(expenses or 0)

    content = f"""
    <h2>Revenue Analyzer</h2>
    <div class="grid">
      <div class="metric"><span class="muted">Total Income</span><strong>₹{float(income or 0):,.2f}</strong></div>
      <div class="metric"><span class="muted">Total Expenses</span><strong>₹{float(expenses or 0):,.2f}</strong></div>
      <div class="metric"><span class="muted">Net Balance</span><strong>₹{profit:,.2f}</strong></div>
    </div>
    <div class="card"><h3>Add Financial Entry</h3>
      <form method="post">
        <label>Business</label><select name="business_id">{business_select}</select>
        <label>Linked Contact (Optional)</label><select name="contact_id">{contact_select}</select>
        <label>Description</label><input name="description" required>
        <label>Amount (₹)</label><input type="number" name="amount" step="0.01" min="0" required>
        <label>Entry Type</label><select name="entry_type"><option>Income</option><option>Expense</option></select>
        <label>Entry Date</label><input type="date" name="entry_date" value="{datetime.date.today().isoformat()}">
        <button type="submit">Save Entry</button>
      </form>
    </div>
    <div class="card"><h3>Financial Ledger</h3>
    {table(entries, ["id", "business", "description", "amount", "entry_type", "entry_date"])}
    <a class="btn" href="/export-revenue">Export Revenue CSV</a></div>
    """
    return layout(content)


# ---------------------------------------------------------
# GROWTH ADVISOR
# ---------------------------------------------------------

@app.route("/growth-advisor")
def growth_advisor():
    stats = ai_stats()
    score = 0
    recommendations = []

    checks = [
        (stats["contacts"] >= 10, "Build a larger customer and prospect database."),
        (stats["opted_in"] >= 5, "Collect WhatsApp consent from interested customers."),
        (stats["leads"] >= 5, "Create and maintain a structured sales pipeline."),
        (stats["revenue"] > 0, "Start recording business income and expenses."),
        (stats["pending_followups"] == 0 and stats["contacts"] > 0,
         "Review pending follow-ups and contact interested leads.")
    ]

    for passed, recommendation in checks:
        if passed:
            score += 20
        else:
            recommendations.append(recommendation)

    if not recommendations:
        recommendations.append(
            "Continue monitoring customer retention, sales conversion and profitability."
        )

    rec_html = "".join(f"<li>{esc(x)}</li>" for x in recommendations)

    content = f"""
    <h2>Growth Advisor</h2>
    <div class="card"><h3>Business Readiness Score</h3>
    <strong style="font-size:42px;color:#1559a5">{score}/100</strong>
    <p class="muted">This is a simple rule-based readiness indicator, not a financial or market valuation.</p></div>
    <div class="card"><h3>Recommended Actions</h3><ol>{rec_html}</ol></div>
    <div class="card"><h3>Business Metrics</h3>
      <p>Total Contacts: {stats['contacts']}</p>
      <p>WhatsApp Opt-in Contacts: {stats['opted_in']}</p>
      <p>Sales Leads: {stats['leads']}</p>
      <p>Revenue: ₹{stats['revenue']:,.2f}</p>
      <p>Net Balance: ₹{stats['profit']:,.2f}</p>
      <p>Pending Follow-ups: {stats['pending_followups']}</p>
    </div>
    """
    return layout(content)


# ---------------------------------------------------------
# SALES PIPELINE
# ---------------------------------------------------------

@app.route("/sales-pipeline", methods=["GET", "POST"])
def sales_pipeline():
    conn = db()

    if request.method == "POST":
        action = request.form.get("action", "add")

        if action == "add":
            business_id = request.form.get("business_id") or get_default_business_id()
            contact_id = request.form.get("contact_id") or None
            title = request.form.get("title", "").strip()
            stage = request.form.get("stage", "New")
            notes = request.form.get("notes", "").strip()

            try:
                expected_value = float(request.form.get("expected_value", "0") or 0)
            except ValueError:
                expected_value = 0

            if title:
                conn.execute("""
                    INSERT INTO sales_leads
                    (business_id, contact_id, title, stage, expected_value,
                     notes, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    business_id, contact_id, title, stage,
                    expected_value, notes, now(), now()
                ))
                conn.commit()
                flash("Sales lead created.")

        elif action == "update":
            lead_id = request.form.get("lead_id")
            stage = request.form.get("stage", "New")
            conn.execute("""
                UPDATE sales_leads SET stage=?, updated_at=? WHERE id=?
            """, (stage, now(), lead_id))
            conn.commit()
            flash("Sales stage updated.")

    leads = conn.execute("""
        SELECT l.id, b.name AS business, c.name AS customer,
               l.title, l.stage, l.expected_value, l.notes, l.created_at
        FROM sales_leads l
        LEFT JOIN businesses b ON b.id=l.business_id
        LEFT JOIN contacts c ON c.id=l.contact_id
        ORDER BY l.id DESC
    """).fetchall()

    businesses_list = conn.execute(
        "SELECT id, name FROM businesses ORDER BY name"
    ).fetchall()
    contacts_list = conn.execute(
        "SELECT id, name FROM contacts ORDER BY name"
    ).fetchall()
    conn.close()

    business_select = "".join(
        f'<option value="{r["id"]}">{esc(r["name"])}</option>'
        for r in businesses_list
    )
    contact_select = '<option value="">No linked contact</option>' + "".join(
        f'<option value="{r["id"]}">{esc(r["name"])}</option>'
        for r in contacts_list
    )

    stages = ["New", "Qualified", "Proposal", "Negotiation", "Won", "Lost"]
    stage_options = "".join(
        f'<option value="{esc(x)}">{esc(x)}</option>' for x in stages
    )

    update_forms = ""
    for lead in leads:
        options = "".join(
            f'<option value="{esc(stage)}" {"selected" if stage == lead["stage"] else ""}>{esc(stage)}</option>'
            for stage in stages
        )
        update_forms += f"""
        <form method="post" style="display:flex;gap:8px;align-items:center">
          <input type="hidden" name="action" value="update">
          <input type="hidden" name="lead_id" value="{lead['id']}">
          <select name="stage" style="margin:0">{options}</select>
          <button type="submit">Update</button>
        </form>
        """

    content = f"""
    <h2>Sales Pipeline</h2>
    <div class="card"><h3>Create Sales Lead</h3>
      <form method="post">
        <input type="hidden" name="action" value="add">
        <label>Business</label><select name="business_id">{business_select}</select>
        <label>Contact</label><select name="contact_id">{contact_select}</select>
        <label>Opportunity Title</label><input name="title" required>
        <label>Sales Stage</label><select name="stage">{stage_options}</select>
        <label>Expected Value (₹)</label><input type="number" name="expected_value" step="0.01" min="0">
        <label>Notes</label><textarea name="notes"></textarea>
        <button type="submit">Create Lead</button>
      </form>
    </div>
    <div class="card"><h3>Pipeline Records</h3>
    {table(leads, ["id", "business", "customer", "title", "stage", "expected_value", "notes", "created_at"])}</div>
    <div class="card"><h3>Update Lead Stages</h3>
    {update_forms if update_forms else "<p>No leads available.</p>"}</div>
    """
    return layout(content)


# ---------------------------------------------------------
# WHATSAPP LIVE - META CLOUD API
# ---------------------------------------------------------

@app.route("/whatsapp-live", methods=["GET", "POST"])
def whatsapp_live():
    import requests

    conn = db()
    business_id = get_default_business_id()
    config = conn.execute("""
        SELECT * FROM wa_api_config
        WHERE business_id=? ORDER BY id DESC LIMIT 1
    """, (business_id,)).fetchone()

    if request.method == "POST":
        action = request.form.get("action", "save_config")

        if action == "save_config":
            phone_number_id = request.form.get("phone_number_id", "").strip()
            waba_id = request.form.get("waba_id", "").strip()
            new_token = request.form.get("access_token", "").strip()
            api_version = request.form.get("api_version", "v22.0").strip()
            old_token = config["access_token"] if config else ""
            access_token = new_token if new_token else old_token

            if config:
                conn.execute("""
                    UPDATE wa_api_config
                    SET phone_number_id=?, waba_id=?, access_token=?,
                        api_version=?, updated_at=? WHERE id=?
                """, (phone_number_id, waba_id, access_token,
                      api_version, now(), config["id"]))
            else:
                conn.execute("""
                    INSERT INTO wa_api_config
                    (business_id, phone_number_id, waba_id,
                     access_token, api_version, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (business_id, phone_number_id, waba_id,
                      access_token, api_version, now()))
            conn.commit()
            flash("WhatsApp configuration saved.")

        elif action in ("send_message", "send_template"):
            phone = normalize_whatsapp_number(request.form.get("phone", ""))
            config = conn.execute("""
                SELECT * FROM wa_api_config
                WHERE business_id=? ORDER BY id DESC LIMIT 1
            """, (business_id,)).fetchone()

            if not config:
                flash("Please save WhatsApp API configuration first.")
            elif not config["access_token"] or not config["phone_number_id"]:
                flash("WhatsApp access token and Phone Number ID are required.")
            elif not phone:
                flash("A valid recipient phone number is required.")
            else:
                version = config["api_version"] or "v22.0"
                api_url = (
                    f"https://graph.facebook.com/{version}/"
                    f"{config['phone_number_id']}/messages"
                )
                headers = {
                    "Authorization": f"Bearer {config['access_token']}",
                    "Content-Type": "application/json"
                }
                template_name = ""
                template_language = ""

                if action == "send_template":
                    template_name = request.form.get("template_name", "").strip()
                    template_language = request.form.get(
                        "template_language", "en_US"
                    ).strip() or "en_US"
                    raw_params = request.form.get("template_params", "").strip()
                    params = [x.strip() for x in raw_params.splitlines() if x.strip()]

                    if not template_name:
                        flash("Meta-approved template name is required.")
                        conn.close()
                        return redirect(url_for("whatsapp_live"))

                    components = []
                    if params:
                        components.append({
                            "type": "body",
                            "parameters": [
                                {"type": "text", "text": value}
                                for value in params
                            ]
                        })
                    payload = {
                        "messaging_product": "whatsapp",
                        "recipient_type": "individual",
                        "to": phone,
                        "type": "template",
                        "template": {
                            "name": template_name,
                            "language": {"code": template_language}
                        }
                    }
                    if components:
                        payload["template"]["components"] = components
                    log_text = (
                        f"Template: {template_name} | Language: {template_language} | "
                        f"Parameters: {', '.join(params)}"
                    )
                else:
                    message = request.form.get("message", "").strip()
                    if not message:
                        flash("Message text is required.")
                        conn.close()
                        return redirect(url_for("whatsapp_live"))
                    payload = {
                        "messaging_product": "whatsapp",
                        "recipient_type": "individual",
                        "to": phone,
                        "type": "text",
                        "text": {"preview_url": False, "body": message}
                    }
                    log_text = message

                try:
                    response = requests.post(
                        api_url, headers=headers, json=payload, timeout=30
                    )
                    try:
                        result = response.json()
                    except ValueError:
                        result = {"response": response.text}

                    meta_id = ""
                    if response.status_code in (200, 201):
                        response_messages = result.get("messages") or []
                        if response_messages:
                            meta_id = response_messages[0].get("id", "")

                    api_status = (
                        "Accepted - awaiting webhook"
                        if response.status_code in (200, 201) else "Failed"
                    )
                    conn.execute("""
                        INSERT INTO messages
                        (business_id, phone, message, direction, status, created_at,
                         meta_message_id, template_name, template_language,
                         api_response, updated_at)
                        VALUES (?, ?, ?, 'Outbound', ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        business_id, phone, log_text, api_status, now(),
                        meta_id, template_name, template_language,
                        json.dumps(result, ensure_ascii=False)[:4000], now()
                    ))
                    conn.commit()

                    if response.status_code in (200, 201):
                        flash(
                            f"Meta accepted the request for +{phone}. "
                            f"Message ID: {meta_id or 'not returned'}. "
                            "Delivery updates depend on webhook configuration."
                        )
                    else:
                        flash(
                            f"WhatsApp API Error {response.status_code}: "
                            f"{str(result)[:500]}"
                        )
                except requests.RequestException as exc:
                    flash("WhatsApp API connection failed: " + str(exc))

    config = conn.execute("""
        SELECT * FROM wa_api_config
        WHERE business_id=? ORDER BY id DESC LIMIT 1
    """, (business_id,)).fetchone()
    phone_number_id = config["phone_number_id"] if config else ""
    waba_id = config["waba_id"] if config else ""
    api_version = config["api_version"] if config else "v22.0"
    token_configured = bool(config and config["access_token"])

    recent_statuses = conn.execute("""
        SELECT id, phone, message, status, meta_message_id, created_at, updated_at
        FROM messages WHERE direction='Outbound'
        ORDER BY id DESC LIMIT 30
    """).fetchall()
    conn.close()

    token_status = "Configured — hidden for security" if token_configured else "Not configured"

    content = f"""
    <h2>WhatsApp Live Integration</h2>
    <div class="card"><h3>Meta WhatsApp Cloud API Configuration</h3>
      <p class="muted">Access tokens are never displayed after saving. Leave the token field blank to retain the existing token.</p>
      <form method="post">
        <input type="hidden" name="action" value="save_config">
        <label>Phone Number ID</label><input name="phone_number_id" value="{esc(phone_number_id)}" required>
        <label>WhatsApp Business Account ID</label><input name="waba_id" value="{esc(waba_id)}">
        <label>Access Token</label><input type="password" name="access_token" autocomplete="new-password" placeholder="Leave blank to keep existing token">
        <label>API Version</label><input name="api_version" value="{esc(api_version)}">
        <p><b>Token status:</b> {esc(token_status)}</p>
        <button type="submit">Save WhatsApp Configuration</button>
      </form>
    </div>
    <div class="card"><h3>Send Free-Text WhatsApp Message</h3>
      <form method="post">
        <input type="hidden" name="action" value="send_message">
        <label>Customer WhatsApp Number</label><input name="phone" placeholder="919876543210" required>
        <label>Message</label><textarea name="message" required></textarea>
        <button type="submit">Send Text Message</button>
      </form>
      <p class="muted">Free text is generally allowed within the customer-service 24-hour window. Outside that window use a Meta-approved template.</p>
    </div>
    <div class="card"><h3>Send Meta-Approved Template</h3>
      <form method="post">
        <input type="hidden" name="action" value="send_template">
        <label>Recipient WhatsApp Number</label><input name="phone" placeholder="919876543210" required>
        <label>Approved Template Name (exact Meta name)</label><input name="template_name" placeholder="hello_world" required>
        <label>Template Language Code</label><input name="template_language" value="en_US" required>
        <label>Body Parameters (one value per line, in template order)</label>
        <textarea name="template_params" placeholder="Example: Customer Name&#10;Order Number&#10;Order Date"></textarea>
        <button type="submit">Send Approved Template</button>
      </form>
      <p class="muted">Use only a template approved in Meta WhatsApp Manager. Template name/language and parameter count/order must match Meta's template definition.</p>
    </div>
    <div class="card"><h3>Recent Outbound Status</h3>
      <p class="muted">Meta API acceptance is not delivery confirmation. Status updates appear when Meta webhook callbacks arrive.</p>
      {table(recent_statuses, ["id", "phone", "message", "status", "meta_message_id", "created_at", "updated_at"])}
    </div>
    <div class="card"><h3>Webhook Configuration</h3>
      <p>Callback URL: <code>{esc(request.url_root.rstrip('/'))}/webhook</code></p>
      <p>Set a strong <code>WA_VERIFY_TOKEN</code> environment variable on Render and use the same value in Meta Webhooks.</p>
      <p>Subscribe the WhatsApp Business Account to the <code>messages</code> webhook field. Set <code>WA_APP_SECRET</code> to your Meta App Secret to validate webhook signatures.</p>
    </div>
    """
    return layout(content)


# ---------------------------------------------------------
# BUSINESS CHATBOT - FIXED PREVIEW AND FAQ SAVE
# ---------------------------------------------------------

@app.route("/business-chatbot", methods=["GET", "POST"])
def business_chatbot():
    business_id = get_default_business_id()

    if not business_id:
        flash("Please create a business profile first.")
        return redirect(url_for("businesses"))

    # FIX: Preview action is handled BEFORE FAQ save logic.
    if request.method == "POST":
        action = request.form.get("action", "save_knowledge")

        if action == "preview":
            customer_question = request.form.get(
                "customer_question", ""
            ).strip()

            if not customer_question:
                flash("Please enter a customer question.")
                return redirect(url_for("business_chatbot"))

            conn = db()
            knowledge = conn.execute("""
                SELECT question, answer
                FROM chatbot_knowledge
                WHERE business_id=?
                ORDER BY id DESC
            """, (business_id,)).fetchall()
            conn.close()

            normalized_question = customer_question.lower().strip()
            matched_answer = (
                "माफ करा, या प्रश्नाचे उत्तर सध्या उपलब्ध नाही. "
                "कृपया आमच्या टीमशी संपर्क साधा."
            )

            best_match = None
            best_score = 0

            for item in knowledge:
                saved_question = item["question"].lower().strip()

                if not saved_question:
                    continue

                if (
                    saved_question in normalized_question
                    or normalized_question in saved_question
                ):
                    best_match = item["answer"]
                    break

                # Basic word-overlap matching
                customer_words = set(re.findall(r"\w+", normalized_question))
                saved_words = set(re.findall(r"\w+", saved_question))
                common_words = customer_words.intersection(saved_words)

                if common_words:
                    score = len(common_words) / max(len(saved_words), 1)
                    if score > best_score:
                        best_score = score
                        best_match = item["answer"]

            if best_match and best_score >= 0.3:
                matched_answer = best_match
            elif best_match and best_score == 0:
                matched_answer = best_match

            content = f"""
            <h2>Business Chatbot</h2>
            <div class="card">
              <h3>Chatbot Preview Result</h3>
              <p><b>Customer:</b> {esc(customer_question)}</p>
              <p><b>Chatbot:</b> {esc(matched_answer)}</p>
              <a class="btn" href="/business-chatbot">Back to Knowledge Base</a>
            </div>
            """
            return layout(content)

        # FAQ SAVE action
        question = request.form.get("question", "").strip()
        answer = request.form.get("answer", "").strip()
        category = request.form.get("category", "General").strip()

        if question and answer:
            conn = db()
            conn.execute("""
                INSERT INTO chatbot_knowledge
                (business_id, question, answer, category, created_at)
                VALUES (?, ?, ?, ?, ?)
            """, (business_id, question, answer, category, now()))
            conn.commit()
            conn.close()
            flash("Chatbot knowledge saved successfully.")
        else:
            flash("Question and answer are required.")

        return redirect(url_for("business_chatbot"))

    conn = db()
    knowledge = conn.execute("""
        SELECT id, question, answer, category, created_at
        FROM chatbot_knowledge
        WHERE business_id=?
        ORDER BY id DESC
    """, (business_id,)).fetchall()
    conn.close()

    content = f"""
    <h2>Business Chatbot Knowledge Base</h2>

    <div class="card">
      <h3>Add FAQ Knowledge</h3>
      <form method="post">
        <input type="hidden" name="action" value="save_knowledge">
        <label>Question</label>
        <input name="question" required>
        <label>Answer</label>
        <textarea name="answer" required></textarea>
        <label>Category</label>
        <input name="category" value="General">
        <button type="submit">Save Knowledge</button>
      </form>
    </div>

    <div class="card">
      <h3>Test Chatbot</h3>
      <form method="post">
        <input type="hidden" name="action" value="preview">
        <label>Customer Question</label>
        <input name="customer_question" required>
        <button type="submit">Preview Answer</button>
      </form>
    </div>

    <div class="card">
      <h3>Knowledge Records</h3>
      {table(knowledge, ["id", "question", "answer", "category", "created_at"])}
    </div>
    """
    return layout(content)


# ---------------------------------------------------------
# REPORTS & ANALYTICS
# ---------------------------------------------------------

@app.route("/reports-analytics")
def reports_analytics():
    conn = db()

    total_businesses = conn.execute(
        "SELECT COUNT(*) c FROM businesses"
    ).fetchone()["c"]
    total_contacts = conn.execute(
        "SELECT COUNT(*) c FROM contacts"
    ).fetchone()["c"]
    opted_contacts = conn.execute(
        "SELECT COUNT(*) c FROM contacts WHERE opt_in=1"
    ).fetchone()["c"]
    total_messages = conn.execute(
        "SELECT COUNT(*) c FROM messages"
    ).fetchone()["c"]
    total_campaigns = conn.execute(
        "SELECT COUNT(*) c FROM campaigns"
    ).fetchone()["c"]

    income = conn.execute("""
        SELECT COALESCE(SUM(amount),0) total
        FROM revenue_entries WHERE entry_type='Income'
    """).fetchone()["total"]
    expenses = conn.execute("""
        SELECT COALESCE(SUM(amount),0) total
        FROM revenue_entries WHERE entry_type='Expense'
    """).fetchone()["total"]

    pipeline = conn.execute("""
        SELECT stage, COUNT(*) total,
               COALESCE(SUM(expected_value),0) expected_value
        FROM sales_leads GROUP BY stage ORDER BY stage
    """).fetchall()

    monthly = conn.execute("""
        SELECT substr(entry_date,1,7) AS month,
               entry_type, SUM(amount) AS total
        FROM revenue_entries
        GROUP BY substr(entry_date,1,7), entry_type
        ORDER BY month DESC LIMIT 24
    """).fetchall()
    conn.close()

    profit = float(income or 0) - float(expenses or 0)

    content = f"""
    <h2>Reports & Analytics</h2>
    <div class="grid">
      <div class="metric"><span class="muted">Businesses</span><strong>{total_businesses}</strong></div>
      <div class="metric"><span class="muted">Contacts</span><strong>{total_contacts}</strong></div>
      <div class="metric"><span class="muted">WhatsApp Opt-in</span><strong>{opted_contacts}</strong></div>
      <div class="metric"><span class="muted">Messages</span><strong>{total_messages}</strong></div>
      <div class="metric"><span class="muted">Campaigns</span><strong>{total_campaigns}</strong></div>
      <div class="metric"><span class="muted">Net Balance</span><strong>₹{profit:,.2f}</strong></div>
    </div>
    <div class="card"><h3>Sales Pipeline Report</h3>
    {table(pipeline, ["stage", "total", "expected_value"])}</div>
    <div class="card"><h3>Monthly Financial Report</h3>
    {table(monthly, ["month", "entry_type", "total"])}</div>
    <div class="card"><h3>Export Reports</h3>
      <a class="btn" href="/export-messages">Export Messages</a>
      <a class="btn" href="/export-revenue">Export Revenue</a>
    </div>
    """
    return layout(content)


# ---------------------------------------------------------
# SAAS ACCOUNT MANAGEMENT
# ---------------------------------------------------------

@app.route("/saas-accounts", methods=["GET", "POST"])
def saas_accounts():
    conn = db()

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        role = request.form.get("role", "Owner")
        business_id = request.form.get("business_id") or None

        allowed_roles = ["Owner", "Manager", "Staff"]

        if role not in allowed_roles:
            flash("Invalid account role.")
        elif not name or not email or len(password) < 12:
            flash("Name and email are required. Password must be at least 12 characters.")
        else:
            try:
                conn.execute("""
                    INSERT INTO saas_users
                    (business_id, name, email, password_hash,
                     role, active, created_at)
                    VALUES (?, ?, ?, ?, ?, 1, ?)
                """, (
                    business_id, name, email,
                    generate_password_hash(password), role, now()
                ))
                conn.commit()
                flash(f"{role} account created successfully.")
            except sqlite3.IntegrityError:
                flash("This email address already exists.")

    users = conn.execute("""
        SELECT u.id, u.name, u.email, u.role, u.active,
               b.name AS business, u.created_at
        FROM saas_users u LEFT JOIN businesses b ON b.id=u.business_id
        ORDER BY u.id DESC
    """).fetchall()

    businesses_list = conn.execute(
        "SELECT id, name FROM businesses ORDER BY name"
    ).fetchall()
    conn.close()

    business_select = "".join(
        f'<option value="{r["id"]}">{esc(r["name"])}</option>'
        for r in businesses_list
    )

    content = f"""
    <h2>SaaS Account Management</h2>
    <div class="card"><h3>Create Business User</h3>
      <form method="post">
        <label>Full Name</label><input name="name" required>
        <label>Email</label><input type="email" name="email" required>
        <label>Password (minimum 12 characters)</label><input type="password" name="password" minlength="12" required>
        <label>Business</label><select name="business_id">{business_select}</select>
        <label>Role</label><select name="role">
          <option value="Owner">Owner</option>
          <option value="Manager">Manager</option>
          <option value="Staff">Staff</option>
        </select>
        <button type="submit">Create Account</button>
      </form>
    </div>
    <div class="card"><h3>Registered SaaS Users</h3>
    {table(users, ["id", "name", "email", "role", "active", "business", "created_at"])}</div>
    """
    return layout(content)


# ---------------------------------------------------------
# AUTHENTICATION
# ---------------------------------------------------------

def current_user():
    return session.get("user")


def login_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if not current_user():
            return redirect(url_for("login"))
        return function(*args, **kwargs)
    return wrapper


def bootstrap_super_admin():
    email = os.environ.get("SUPERADMIN_EMAIL", "").strip().lower()
    password = os.environ.get("SUPERADMIN_PASSWORD", "")

    if not email or not password:
        print("WARNING: SUPERADMIN_EMAIL / SUPERADMIN_PASSWORD not configured.")
        return

    if len(password) < 12:
        raise RuntimeError("SUPERADMIN_PASSWORD must be at least 12 characters.")

    conn = db()
    existing = conn.execute(
        "SELECT id FROM saas_users WHERE email=?", (email,)
    ).fetchone()

    if existing:
        conn.execute("""
            UPDATE saas_users SET role='Super Admin', active=1 WHERE id=?
        """, (existing["id"],))
    else:
        conn.execute("""
            INSERT INTO saas_users
            (business_id, name, email, password_hash, role, active, created_at)
            VALUES (NULL, ?, ?, ?, 'Super Admin', 1, ?)
        """, (
            "Super Admin", email,
            generate_password_hash(password), now()
        ))

    conn.commit()
    conn.close()
    print("Super Admin account initialized.")


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user():
        if current_user().get("role") == "Super Admin":
            return redirect(url_for("home"))
        return redirect(url_for("tenant_workspace"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        conn = db()
        user = conn.execute("""
            SELECT id, business_id, name, email, password_hash, role, active
            FROM saas_users WHERE email=?
        """, (email,)).fetchone()
        conn.close()

        if (
            user and user["active"] == 1
            and check_password_hash(user["password_hash"], password)
        ):
            session.clear()
            session.permanent = True
            session["user"] = {
                "id": user["id"],
                "business_id": user["business_id"],
                "name": user["name"],
                "email": user["email"],
                "role": user["role"]
            }
            flash("Login successful.")
            if user["role"] == "Super Admin":
                return redirect(url_for("home"))
            return redirect(url_for("tenant_workspace"))

        flash("Invalid email or password, or account inactive.")

    content = """
    <h2>CyberBridge WA Suite Login</h2>
    <div class="card" style="max-width:450px;margin:auto">
      <h3>Secure Login</h3>
      <form method="post">
        <label>Email Address</label>
        <input type="email" name="email" required autocomplete="username">
        <label>Password</label>
        <input type="password" name="password" required autocomplete="current-password">
        <button type="submit">Login</button>
      </form>
      <p class="muted">Contact your administrator if you do not have an account.</p>
    </div>
    """
    return layout(content)


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.")
    return redirect(url_for("login"))


# ---------------------------------------------------------
# BUSINESS USER PORTAL
# ---------------------------------------------------------

@app.route("/portal", methods=["GET", "POST"])
@login_required
def portal():
    user = current_user()

    if user["role"] == "Super Admin":
        return redirect(url_for("home"))
    return redirect(url_for("tenant_workspace"))

    business_id = user.get("business_id")
    if not business_id:
        abort(403)

    conn = db()
    business = conn.execute("""
        SELECT id, name, business_type FROM businesses WHERE id=?
    """, (business_id,)).fetchone()

    if not business:
        conn.close()
        abort(403)

    if request.method == "POST":
        if user["role"] != "Owner":
            conn.close()
            abort(403)

        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        role = request.form.get("role", "Staff")

        if role not in ["Manager", "Staff"]:
            flash("Owner can create Manager or Staff accounts only.")
        elif not name or not email or len(password) < 12:
            flash("Name, email and password (minimum 12 characters) are required.")
        else:
            try:
                conn.execute("""
                    INSERT INTO saas_users
                    (business_id, name, email, password_hash,
                     role, active, created_at)
                    VALUES (?, ?, ?, ?, ?, 1, ?)
                """, (
                    business_id, name, email,
                    generate_password_hash(password), role, now()
                ))
                conn.commit()
                flash(f"{role} account created successfully.")
            except sqlite3.IntegrityError:
                flash("This email address already exists.")

    metrics = {}
    metrics["Contacts"] = conn.execute(
        "SELECT COUNT(*) c FROM contacts WHERE business_id=?",
        (business_id,)
    ).fetchone()["c"]
    metrics["Opt-in Contacts"] = conn.execute(
        "SELECT COUNT(*) c FROM contacts WHERE business_id=? AND opt_in=1",
        (business_id,)
    ).fetchone()["c"]
    metrics["Messages"] = conn.execute(
        "SELECT COUNT(*) c FROM messages WHERE business_id=?",
        (business_id,)
    ).fetchone()["c"]
    metrics["Sales Leads"] = conn.execute(
        "SELECT COUNT(*) c FROM sales_leads WHERE business_id=?",
        (business_id,)
    ).fetchone()["c"]

    contacts_list = conn.execute("""
        SELECT id, name, phone, email, customer_type,
               followup_status, created_at
        FROM contacts WHERE business_id=?
        ORDER BY id DESC LIMIT 100
    """, (business_id,)).fetchall()

    users = conn.execute("""
        SELECT id, name, email, role, active, created_at
        FROM saas_users WHERE business_id=? ORDER BY id DESC
    """, (business_id,)).fetchall()
    conn.close()

    cards = "".join(
        f'<div class="metric"><span class="muted">{esc(k)}</span><strong>{v}</strong></div>'
        for k, v in metrics.items()
    )

    user_management = ""
    if user["role"] == "Owner":
        user_management = f"""
        <div class="card"><h3>Create Manager / Staff Account</h3>
          <form method="post">
            <label>Name</label><input name="name" required>
            <label>Email</label><input type="email" name="email" required>
            <label>Password (minimum 12 characters)</label>
            <input type="password" name="password" minlength="12" required>
            <label>Role</label>
            <select name="role"><option value="Manager">Manager</option><option value="Staff">Staff</option></select>
            <button type="submit">Create User</button>
          </form>
        </div>
        <div class="card"><h3>Team Members</h3>
        {table(users, ["id", "name", "email", "role", "active", "created_at"])}</div>
        """

    content = f"""
    <h2>Business Portal</h2>
    <div class="card"><h3>{esc(business["name"])}</h3>
      <p>Business Type: {esc(business["business_type"])}</p>
      <p>Logged in as: {esc(user["name"])} ({esc(user["role"])})</p>
    </div>
    <div class="grid">{cards}</div>
    <div class="card"><h3>Customer Directory</h3>
    {table(contacts_list, ["id", "name", "phone", "email", "customer_type", "followup_status", "created_at"])}</div>
    {user_management}
    <div class="card"><a class="btn" href="/logout">Logout</a></div>
    """
    return layout(content)


# ---------------------------------------------------------
# CSRF PROTECTION
# ---------------------------------------------------------

def csrf_token():
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


@app.before_request
def security_middleware():
    endpoint = request.endpoint
    csrf_token()

    if request.method == "POST" and request.path != "/webhook":
        submitted_token = request.form.get("_csrf_token", "")
        saved_token = session.get("_csrf_token", "")

        if (
            not submitted_token or not saved_token
            or not secrets.compare_digest(submitted_token, saved_token)
        ):
            abort(400, description="Invalid CSRF token. Refresh and try again.")

    public_endpoints = {"login", "health", "webhook", "static"}

    if endpoint in public_endpoints:
        return None

    user = current_user()
    if not user:
        return redirect(url_for("login"))

    if user.get("role") != "Super Admin":
        if endpoint not in {"portal", "logout", "tenant_workspace", "tenant_contacts", "tenant_campaigns", "tenant_revenue", "tenant_leads", "tenant_automation"}:
            abort(403)


@app.after_request
def inject_csrf_token(response):
    content_type = response.headers.get("Content-Type", "")

    if "text/html" not in content_type or response.status_code >= 400:
        return response

    try:
        body = response.get_data(as_text=True)
        token = csrf_token()

        hidden_field = (
            '<input type="hidden" name="_csrf_token" value="'
            + html.escape(token, quote=True) + '">'
        )

        pattern = re.compile(
            r'(<form\b[^>]*\bmethod\s*=\s*["\']?post["\']?[^>]*>)',
            re.IGNORECASE
        )

        def add_token(match):
            form_tag = match.group(1)
            if "_csrf_token" in form_tag:
                return form_tag
            return form_tag + hidden_field

        body = pattern.sub(add_token, body)
        response.set_data(body)

    except Exception:
        app.logger.exception("CSRF form injection failed.")

    return response


# ---------------------------------------------------------
# HEALTH CHECK
# ---------------------------------------------------------

@app.route("/health")
def health():
    try:
        conn = db()
        conn.execute("SELECT 1").fetchone()
        conn.close()
        return {
            "status": "healthy",
            "application": "CyberBridge WA Suite V2",
            "database": "connected",
            "timestamp": now()
        }, 200
    except Exception as exc:
        app.logger.exception("Health check failed.")
        return {"status": "unhealthy", "error": str(exc)}, 500


# ---------------------------------------------------------
# META WEBHOOK PLACEHOLDER
# ---------------------------------------------------------

@app.route("/webhook", methods=["GET", "POST"])
def webhook():
    if request.method == "GET":
        verify_token = os.environ.get("WA_VERIFY_TOKEN", "")
        mode = request.args.get("hub.mode")
        token = request.args.get("hub.verify_token")
        challenge = request.args.get("hub.challenge")

        if (
            mode == "subscribe" and verify_token
            and secrets.compare_digest(token or "", verify_token)
        ):
            return Response(challenge or "", status=200)

        return Response("Webhook verification failed", status=403)

    # Validate Meta signature if the App Secret is configured.
    app_secret = os.environ.get("WA_APP_SECRET", "").strip()
    raw_body = request.get_data()

    if app_secret:
        signature = request.headers.get("X-Hub-Signature-256", "")
        expected = "sha256=" + hmac.new(
            app_secret.encode("utf-8"), raw_body, hashlib.sha256
        ).hexdigest()
        if not signature or not hmac.compare_digest(signature, expected):
            app.logger.warning("Rejected WhatsApp webhook: invalid signature.")
            return Response("Invalid webhook signature", status=403)
    else:
        app.logger.warning("WA_APP_SECRET not configured; webhook signature not validated.")

    try:
        payload = json.loads(raw_body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return Response("Invalid JSON", status=400)

    try:
        conn = db()
        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value", {})
                for status_item in value.get("statuses", []):
                    meta_id = status_item.get("id", "")
                    meta_status = status_item.get("status", "").capitalize()
                    recipient = status_item.get("recipient_id", "")
                    timestamp = status_item.get("timestamp", "")
                    errors = status_item.get("errors", [])
                    detail = ""
                    if errors:
                        detail = " | ".join(
                            str(error.get("code", "")) + ": " +
                            str(error.get("title", error.get("message", "")))
                            for error in errors
                        )
                    if not meta_id:
                        continue
                    final_status = meta_status or "Unknown"
                    if detail:
                        final_status += " — " + detail[:300]
                    conn.execute("""
                        UPDATE messages SET status=?, updated_at=?
                        WHERE meta_message_id=?
                    """, (final_status, now(), meta_id))
                    app.logger.info(
                        "WhatsApp status webhook: id=%s status=%s recipient=%s timestamp=%s",
                        meta_id, meta_status, recipient, timestamp
                    )
        conn.commit()
        conn.close()
    except Exception:
        app.logger.exception("WhatsApp webhook status processing failed.")
        return Response("Webhook processing error", status=500)

    return {"status": "processed"}, 200



# ---------------------------------------------------------
# BUSINESS TENANT WORKSPACE (business users only)
# Uses existing tables; no destructive schema changes.
# ---------------------------------------------------------

def tenant_user():
    user = current_user()
    if not user or user.get("role") == "Super Admin":
        abort(403)
    business_id = user.get("business_id")
    if not business_id:
        abort(403)
    return user, int(business_id)


def tenant_layout(title, active, content):
    links = [
        ("/workspace", "Overview"),
        ("/workspace/contacts", "CRM Contacts"),
        ("/workspace/campaigns", "Campaigns"),
        ("/workspace/revenue", "Revenue"),
        ("/workspace/leads", "Sales Pipeline"),
        ("/automation", "Smart Automation"),
        ("/portal", "Team & Account"),
        ("/logout", "Logout"),
    ]
    nav = " ".join(
        f'<a class="btn" style="background:{"#0f766e" if path==active else "#334155"};margin:3px" href="{path}">{esc(label)}</a>'
        for path, label in links
    )
    return layout(f'<div class="card"><h2>{esc(title)}</h2><p>{nav}</p></div>{content}')


@app.route("/workspace")
@login_required
def tenant_workspace():
    user, business_id = tenant_user()
    conn = db()
    business = conn.execute("SELECT name,business_type FROM businesses WHERE id=?", (business_id,)).fetchone()
    if not business:
        conn.close(); abort(403)
    counts = {
        "Contacts": conn.execute("SELECT COUNT(*) c FROM contacts WHERE business_id=?", (business_id,)).fetchone()["c"],
        "Opt-in Contacts": conn.execute("SELECT COUNT(*) c FROM contacts WHERE business_id=? AND opt_in=1", (business_id,)).fetchone()["c"],
        "Campaigns": conn.execute("SELECT COUNT(*) c FROM campaigns WHERE business_id=?", (business_id,)).fetchone()["c"],
        "Messages": conn.execute("SELECT COUNT(*) c FROM messages WHERE business_id=?", (business_id,)).fetchone()["c"],
        "Revenue Entries": conn.execute("SELECT COUNT(*) c FROM revenue_entries WHERE business_id=?", (business_id,)).fetchone()["c"],
        "Sales Leads": conn.execute("SELECT COUNT(*) c FROM sales_leads WHERE business_id=?", (business_id,)).fetchone()["c"],
    }
    recent = conn.execute("SELECT name,phone,email,opt_in,customer_type,created_at FROM contacts WHERE business_id=? ORDER BY id DESC LIMIT 10", (business_id,)).fetchall()
    conn.close()
    cards = "".join(f'<div class="metric"><span class="muted">{esc(k)}</span><strong>{v}</strong></div>' for k,v in counts.items())
    content = f'<div class="card"><h3>{esc(business["name"])}</h3><p>Business type: {esc(business["business_type"])} | Signed in: {esc(user["name"])} ({esc(user["role"])})</p></div><div class="grid">{cards}</div><div class="card"><h3>Latest Contacts (your business only)</h3>{table(recent,["name","phone","email","opt_in","customer_type","created_at"])}</div>'
    return tenant_layout("Business Workspace", "/workspace", content)


@app.route("/workspace/contacts", methods=["GET","POST"])
@login_required
def tenant_contacts():
    user, business_id = tenant_user(); conn=db()
    if request.method == "POST":
        name=request.form.get("name","").strip(); phone=normalize_whatsapp_number(request.form.get("phone","")); email=request.form.get("email","").strip()
        source=request.form.get("source","Website").strip(); tags=request.form.get("tags","").strip(); opt_in=1 if request.form.get("opt_in")=="on" else 0
        if not name: flash("Contact name is required.")
        else:
            conn.execute("INSERT INTO contacts (business_id,name,phone,email,source,tags,opt_in,customer_type,followup_status,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",(business_id,name,phone,email,source,tags,opt_in,request.form.get("customer_type","Lead"),"Pending",now()))
            conn.commit(); flash("Contact saved in your business CRM.")
    rows=conn.execute("SELECT id,name,phone,email,source,opt_in,customer_type,followup_status,created_at FROM contacts WHERE business_id=? ORDER BY id DESC",(business_id,)).fetchall(); conn.close()
    content=f'<div class="card"><h3>Add CRM Contact</h3><form method="post"><label>Name</label><input name="name" required><label>WhatsApp / Phone</label><input name="phone"><label>Email</label><input type="email" name="email"><label>Source</label><input name="source" value="Website"><label>Tags</label><input name="tags"><label>Customer Type</label><select name="customer_type"><option>Lead</option><option>Customer</option><option>VIP</option><option>Partner</option></select><label><input type="checkbox" name="opt_in"> WhatsApp consent / opt-in confirmed</label><button type="submit">Save Contact</button></form><p class="muted">Marketing sends should only target contacts with recorded consent and follow WhatsApp policy.</p></div><div class="card"><h3>Your CRM Contacts</h3>{table(rows,["id","name","phone","email","source","opt_in","customer_type","followup_status","created_at"])}</div>'
    return tenant_layout("CRM Contacts", "/workspace/contacts", content)


@app.route("/workspace/campaigns", methods=["GET","POST"])
@login_required
def tenant_campaigns():
    user,business_id=tenant_user(); conn=db()
    if request.method=="POST":
        name=request.form.get("name","").strip(); message=request.form.get("message","").strip()
        if not name or not message: flash("Campaign name and message are required.")
        else:
            total=conn.execute("SELECT COUNT(*) c FROM contacts WHERE business_id=? AND opt_in=1",(business_id,)).fetchone()["c"]
            conn.execute("INSERT INTO campaigns (business_id,name,message,total_contacts,status,created_at) VALUES (?,?,?,?,?,?)",(business_id,name,message,total,"Draft",now()))
            conn.commit(); flash(f"Campaign draft saved. Eligible opted-in contacts: {total}. Sending is not triggered here.")
    rows=conn.execute("SELECT id,name,message,total_contacts,status,created_at FROM campaigns WHERE business_id=? ORDER BY id DESC",(business_id,)).fetchall(); conn.close()
    content=f'<div class="card"><h3>Create Campaign Draft</h3><form method="post"><label>Campaign Name</label><input name="name" required><label>Message (draft)</label><textarea name="message" required></textarea><button type="submit">Save Draft</button></form><p class="muted">This workspace saves campaign drafts only. Live WhatsApp sending requires the Super Admin-managed Meta Cloud API setup and approved templates.</p></div><div class="card"><h3>Your Campaigns</h3>{table(rows,["id","name","message","total_contacts","status","created_at"])}</div>'
    return tenant_layout("Campaigns", "/workspace/campaigns", content)


@app.route("/workspace/revenue", methods=["GET","POST"])
@login_required
def tenant_revenue():
    user,business_id=tenant_user(); conn=db()
    if request.method=="POST":
        description=request.form.get("description","").strip(); amount=request.form.get("amount","0"); entry_type=request.form.get("entry_type","Income"); entry_date=request.form.get("entry_date") or datetime.date.today().isoformat()
        try: amount=float(amount)
        except ValueError: amount=-1
        if not description or amount<0 or entry_type not in ["Income","Expense"]: flash("Enter a valid description, amount and type.")
        else:
            conn.execute("INSERT INTO revenue_entries (business_id,description,amount,entry_type,entry_date,created_at) VALUES (?,?,?,?,?,?)",(business_id,description,amount,entry_type,entry_date,now())); conn.commit(); flash("Revenue entry saved.")
    rows=conn.execute("SELECT id,description,amount,entry_type,entry_date,created_at FROM revenue_entries WHERE business_id=? ORDER BY id DESC",(business_id,)).fetchall()
    total=conn.execute("SELECT COALESCE(SUM(CASE WHEN entry_type='Income' THEN amount ELSE -amount END),0) total FROM revenue_entries WHERE business_id=?",(business_id,)).fetchone()["total"]; conn.close()
    content=f'<div class="metric"><span class="muted">Net recorded amount</span><strong>₹{total:,.2f}</strong></div><div class="card"><h3>Add Income / Expense</h3><form method="post"><label>Description</label><input name="description" required><label>Amount (INR)</label><input name="amount" type="number" min="0" step="0.01" required><label>Type</label><select name="entry_type"><option>Income</option><option>Expense</option></select><label>Date</label><input type="date" name="entry_date"><button type="submit">Save Entry</button></form></div><div class="card"><h3>Your Revenue Entries</h3>{table(rows,["id","description","amount","entry_type","entry_date","created_at"])}</div>'
    return tenant_layout("Revenue Analyzer", "/workspace/revenue", content)


@app.route("/workspace/leads", methods=["GET","POST"])
@login_required
def tenant_leads():
    user,business_id=tenant_user(); conn=db()
    if request.method=="POST":
        title=request.form.get("title","").strip(); stage=request.form.get("stage","New"); notes=request.form.get("notes","").strip(); value=request.form.get("expected_value","0")
        try: value=float(value)
        except ValueError: value=-1
        if not title or value<0 or stage not in ["New","Qualified","Proposal","Negotiation","Won","Lost"]: flash("Enter valid lead details.")
        else:
            conn.execute("INSERT INTO sales_leads (business_id,title,stage,expected_value,notes,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",(business_id,title,stage,value,notes,now(),now())); conn.commit(); flash("Sales lead added.")
    rows=conn.execute("SELECT id,title,stage,expected_value,notes,created_at,updated_at FROM sales_leads WHERE business_id=? ORDER BY id DESC",(business_id,)).fetchall(); conn.close()
    content=f'<div class="card"><h3>Add Sales Lead</h3><form method="post"><label>Lead / Opportunity</label><input name="title" required><label>Stage</label><select name="stage"><option>New</option><option>Qualified</option><option>Proposal</option><option>Negotiation</option><option>Won</option><option>Lost</option></select><label>Expected Value (INR)</label><input name="expected_value" type="number" min="0" step="0.01"><label>Notes</label><textarea name="notes"></textarea><button type="submit">Save Lead</button></form></div><div class="card"><h3>Your Sales Pipeline</h3>{table(rows,["id","title","stage","expected_value","notes","created_at","updated_at"])}</div>'
    return tenant_layout("Sales Pipeline", "/workspace/leads", content)


# ---------------------------------------------------------
# SMART CUSTOMER AUTOMATION (V3 add-on; migration-safe)
# ---------------------------------------------------------

@app.route("/automation", methods=["GET", "POST"])
@login_required
def tenant_automation():
    user = current_user()
    # Super Admin can select business context. Tenant users remain restricted
    # to the business assigned to their own account.
    if user and user.get("role") == "Super Admin":
        selected_business = request.form.get("business_id") if request.method == "POST" else request.args.get("business_id")
        try:
            business_id = int(selected_business) if selected_business else get_default_business_id()
        except (TypeError, ValueError):
            business_id = None
        check_conn = db()
        valid_business = check_conn.execute("SELECT id FROM businesses WHERE id=?", (business_id,)).fetchone() if business_id else None
        check_conn.close()
        if not valid_business:
            abort(403)
    else:
        user, business_id = tenant_user()
    conn = db()
    contacts = conn.execute(
        "SELECT id,name,phone,opt_in FROM contacts WHERE business_id=? ORDER BY name",
        (business_id,)
    ).fetchall()
    if request.method == "POST":
        action = request.form.get("action", "").strip()
        contact_id = request.form.get("contact_id", type=int)
        contact = conn.execute(
            "SELECT id,name,phone,opt_in FROM contacts WHERE id=? AND business_id=?",
            (contact_id, business_id)
        ).fetchone() if contact_id else None
        if action == "call_log":
            status = request.form.get("call_status", "Completed")
            notes = request.form.get("call_notes", "").strip()
            followup_at = request.form.get("followup_at", "").strip()
            if not contact or status not in ["Completed", "Missed", "No Answer"]:
                flash("Select a valid customer and call status.")
            else:
                conn.execute(
                    "INSERT INTO customer_calls(business_id,contact_id,call_status,notes,followup_at,created_at) VALUES(?,?,?,?,?,?)",
                    (business_id, contact_id, status, notes, followup_at or None, now())
                )
                conn.execute(
                    "INSERT INTO customer_events(business_id,contact_id,event_type,details,created_at) VALUES(?,?,?,?,?)",
                    (business_id, contact_id, "Call " + status, notes, now())
                )
                msg = f"नमस्कार {contact['name']}, आजच्या फोनवरील चर्चेबद्दल धन्यवाद. {notes or 'आपल्याला काही मदत हवी असल्यास आम्हाला कळवा.'}"
                conn.execute(
                    "INSERT INTO automation_runs(business_id,contact_id,automation_type,channel,message,status,scheduled_at,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
                    (business_id, contact_id, "Call Follow-up", "WhatsApp", msg, "Queued - Review Before Send", followup_at or now(), now(), now())
                )
                conn.commit()
                flash("Call log saved. WhatsApp follow-up queue तयार झाली; पाठवण्यापूर्वी consent आणि message तपासा.")
        elif action == "payment":
            description = request.form.get("payment_description", "Payment").strip()
            amount = request.form.get("payment_amount", type=float)
            mode = request.form.get("payment_mode", "UPI")
            payment_date = request.form.get("payment_date") or datetime.date.today().isoformat()
            if not contact or amount is None or amount <= 0:
                flash("Valid customer आणि payment amount द्या.")
            else:
                receipt_no = "CBR-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(2).upper()
                conn.execute(
                    "INSERT INTO payment_receipts(business_id,contact_id,receipt_no,description,amount,payment_mode,payment_date,created_at) VALUES(?,?,?,?,?,?,?,?)",
                    (business_id, contact_id, receipt_no, description, amount, mode, payment_date, now())
                )
                conn.execute(
                    "INSERT INTO revenue_entries(business_id,contact_id,description,amount,entry_type,entry_date,created_at) VALUES(?,?,?,?,?,?,?)",
                    (business_id, contact_id, description + " | Receipt " + receipt_no, amount, "Income", payment_date, now())
                )
                msg = f"नमस्कार {contact['name']}, आपले ₹{amount:,.2f} payment प्राप्त झाले. पावती क्रमांक: {receipt_no}. धन्यवाद!"
                conn.execute(
                    "INSERT INTO automation_runs(business_id,contact_id,automation_type,channel,message,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                    (business_id, contact_id, "Payment Receipt Confirmation", "WhatsApp", msg, "Queued - Review Before Send", now(), now(), now())
                )
                conn.commit()
                flash(f"Payment आणि receipt record saved ({receipt_no}). WhatsApp confirmation queue झाली.")
        elif action == "queue_message":
            kind = request.form.get("automation_type", "Customer Follow-up")
            message = request.form.get("automation_message", "").strip()
            scheduled_at = request.form.get("scheduled_at", "").strip()
            allowed_kinds = ["Festival Greeting", "Birthday Greeting", "Payment Reminder", "Quotation Follow-up", "New Enquiry Welcome", "Service Feedback", "Customer Follow-up"]
            if not contact or not message or kind not in allowed_kinds:
                flash("Customer, message आणि valid automation type निवडा.")
            elif not contact["opt_in"]:
                flash("या contact साठी WhatsApp opt-in नोंदलेले नाही. Message queue करण्याआधी consent घ्या.")
            else:
                conn.execute(
                    "INSERT INTO automation_runs(business_id,contact_id,automation_type,channel,message,status,scheduled_at,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
                    (business_id, contact_id, kind, "WhatsApp", message, "Queued - Review Before Send", scheduled_at or now(), now(), now())
                )
                conn.commit()
                flash("Automation message queue मध्ये save झाला. Live sending साठी Meta Cloud API आणि approved template लागेल.")
        else:
            flash("Unknown automation action.")

    run_rows = conn.execute(
        "SELECT r.id,c.name,r.automation_type,r.message,r.status,r.scheduled_at,r.created_at FROM automation_runs r LEFT JOIN contacts c ON c.id=r.contact_id WHERE r.business_id=? ORDER BY r.id DESC LIMIT 50",
        (business_id,)
    ).fetchall()
    call_rows = conn.execute(
        "SELECT cc.id,c.name,cc.call_status,cc.notes,cc.followup_at,cc.created_at FROM customer_calls cc LEFT JOIN contacts c ON c.id=cc.contact_id WHERE cc.business_id=? ORDER BY cc.id DESC LIMIT 25",
        (business_id,)
    ).fetchall()
    receipt_rows = conn.execute(
        "SELECT pr.id,pr.receipt_no,c.name,pr.description,pr.amount,pr.payment_mode,pr.payment_date FROM payment_receipts pr LEFT JOIN contacts c ON c.id=pr.contact_id WHERE pr.business_id=? ORDER BY pr.id DESC LIMIT 25",
        (business_id,)
    ).fetchall()
    conn.close()
    contact_options = "".join(
        f'<option value="{c["id"]}">{esc(c["name"])} — {esc(c["phone"])} (Opt-in: {"Yes" if c["opt_in"] else "No"})</option>'
        for c in contacts
    )
    admin_business_selector = ""
    if user and user.get("role") == "Super Admin":
        admin_business_selector = f'''<div class="card"><h3>Super Admin — Select Business</h3>
          <form method="get" action="/automation">
            <label>Business Workspace</label>
            <select name="business_id" required>{business_options(business_id)}</select>
            <button type="submit">Open Selected Business Automation</button>
          </form>
        </div>'''

    content = f'''{admin_business_selector}<div class="card"><h2>Smart Customer Automation • V3</h2>
      <p>Call follow-up, payment receipt, reminders, greetings, quote follow-up आणि customer journey queue एकाच ठिकाणी.</p>
      <p class="muted"><b>Important:</b> या version मध्ये events/queue/records तयार होतात. Queue म्हणजे live WhatsApp delivery नाही. Live sending साठी Meta Cloud API config, opt-in आणि लागू असल्यास approved templates लागतात. Scheduled jobs साठी hosting वर scheduler/worker जोडावा लागेल.</p></div>
      <div class="grid"><div class="card"><h3>📞 Call → Follow-up</h3><form method="post"><input type="hidden" name="business_id" value="{business_id}"><input type="hidden" name="action" value="call_log"><label>Customer</label><select name="contact_id" required>{contact_options}</select><label>Call Status</label><select name="call_status"><option>Completed</option><option>Missed</option><option>No Answer</option></select><label>Call Notes / Follow-up text</label><textarea name="call_notes" placeholder="Discussed demo; send quotation"></textarea><label>Follow-up time (optional)</label><input name="followup_at" type="datetime-local"><button type="submit">Save Call & Queue Follow-up</button></form></div>
      <div class="card"><h3>💳 Payment → Receipt Confirmation</h3><form method="post"><input type="hidden" name="business_id" value="{business_id}"><input type="hidden" name="action" value="payment"><label>Customer</label><select name="contact_id" required>{contact_options}</select><label>Payment description</label><input name="payment_description" required value="Service Payment"><label>Amount ₹</label><input name="payment_amount" type="number" min="0.01" step="0.01" required><label>Mode</label><select name="payment_mode"><option>UPI</option><option>Cash</option><option>Bank Transfer</option><option>Card</option><option>Other</option></select><label>Date</label><input name="payment_date" type="date"><button type="submit">Record Payment & Queue Receipt Msg</button></form></div>
      <div class="card"><h3>🎉 Customer Message Automation</h3><form method="post"><input type="hidden" name="business_id" value="{business_id}"><input type="hidden" name="action" value="queue_message"><label>Customer (WhatsApp opt-in required)</label><select name="contact_id" required>{contact_options}</select><label>Automation Type</label><select name="automation_type"><option>Festival Greeting</option><option>Birthday Greeting</option><option>Payment Reminder</option><option>Quotation Follow-up</option><option>New Enquiry Welcome</option><option>Service Feedback</option><option>Customer Follow-up</option></select><label>Message (Marathi / English)</label><textarea name="automation_message" required placeholder="नमस्कार ग्राहक, ..."></textarea><label>Schedule (optional)</label><input name="scheduled_at" type="datetime-local"><button type="submit">Queue Message</button></form></div></div>
      <div class="card"><h3>Automation Queue / History</h3>{table(run_rows,["id","name","automation_type","message","status","scheduled_at","created_at"])}</div>
      <div class="card"><h3>Call History</h3>{table(call_rows,["id","name","call_status","notes","followup_at","created_at"])}</div>
      <div class="card"><h3>Payment Receipts (Record)</h3>{table(receipt_rows,["id","receipt_no","name","description","amount","payment_mode","payment_date"])}</div>'''
    return tenant_layout("Smart Customer Automation", "/automation", content)


# ---------------------------------------------------------
# APPLICATION INITIALIZATION
# ---------------------------------------------------------

init_db()
bootstrap_super_admin()


# ---------------------------------------------------------
# RUN APPLICATION
# ---------------------------------------------------------

if __name__ == "__main__":
    print("CyberBridge WA Suite V2 + Smart Automation V3 starting...")
    print("Local URL: http://127.0.0.1:5000")

    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "5000")),
        debug=False
    )
