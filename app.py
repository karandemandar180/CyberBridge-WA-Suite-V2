
from flask import Flask, request, redirect, url_for, render_template_string, flash
import sqlite3
import os
import csv
import io
import datetime
import json
import html

# =========================================================
# CYBERBRIDGE WA SUITE V2
# Universal WhatsApp Business Automation Demo
# CyberBridge Digital Solutions, Pune
# =========================================================

APP_DIR = os.path.dirname(os.path.abspath(__file__))

# Render demo database. For production use PostgreSQL/persistent storage.
DB_PATH = os.environ.get(
    "DATABASE_PATH",
    os.path.join(APP_DIR, "wa_suite_v2.db")
)

app = Flask(__name__)
app.secret_key = os.environ.get(
    "SECRET_KEY",
    "change-this-local-demo-key"
)

BUSINESS_TYPES = [
    "General Business",
    "LegalTech / Advocates",
    "Cybersecurity / IT",
    "Real Estate",
    "Education / Coaching",
    "Clinic / Healthcare",
    "Retail / E-commerce",
    "Manufacturing",
    "Hotel / Travel",
    "Dairy / Agriculture",
    "Freelancer / Consultant",
    "Other"
]


# =========================================================
# DATABASE
# =========================================================

def db():
    c = sqlite3.connect(DB_PATH, timeout=20)
    c.row_factory = sqlite3.Row
    return c


def now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def esc(s):
    return (s or "").strip()


def safe(s):
    return html.escape(str(s or ""))


def init_db():
    os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)

    c = db()

    c.executescript("""
    CREATE TABLE IF NOT EXISTS businesses(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        type TEXT NOT NULL,
        phone TEXT DEFAULT '',
        email TEXT DEFAULT '',
        intro TEXT DEFAULT '',
        price_info TEXT DEFAULT '',
        created_at TEXT
    );

    CREATE TABLE IF NOT EXISTS contacts(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        business_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        phone TEXT NOT NULL,
        email TEXT DEFAULT '',
        source TEXT DEFAULT 'Manual',
        tags TEXT DEFAULT '',
        opt_in INTEGER DEFAULT 0,
        created_at TEXT,
        UNIQUE(business_id, phone)
    );

    CREATE TABLE IF NOT EXISTS messages(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        business_id INTEGER,
        contact_id INTEGER,
        kind TEXT,
        body TEXT,
        status TEXT,
        created_at TEXT
    );

    CREATE TABLE IF NOT EXISTS campaigns(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        business_id INTEGER,
        title TEXT,
        body TEXT,
        created_at TEXT,
        status TEXT
    );

    CREATE TABLE IF NOT EXISTS settings(
        key TEXT PRIMARY KEY,
        value TEXT
    );
    """)

    business = c.execute(
        "SELECT id FROM businesses LIMIT 1"
    ).fetchone()

    if not business:
        c.execute("""
            INSERT INTO businesses
            (name, type, intro, price_info, created_at)
            VALUES (?, ?, ?, ?, ?)
        """, (
            "CyberBridge Digital Solutions",
            "Cybersecurity / IT",
            "Welcome to our business. How can we help you?",
            "Please contact us for the latest pricing.",
            now()
        ))

    c.commit()
    c.close()


# =========================================================
# SHARED HTML LAYOUT
# =========================================================

def table(rows, cols):
    if not rows:
        return "<p>No records yet.</p>"

    output = "<table><tr>"

    for col in cols:
        output += "<th>" + safe(col) + "</th>"

    output += "</tr>"

    for row in rows:
        output += "<tr>"

        for col in cols:
            value = row[col] if col in row.keys() else ""
            output += "<td>" + safe(str(value or "")[:240]) + "</td>"

        output += "</tr>"

    output += "</table>"
    return output


def layout(content):
    return render_template_string("""
    <!doctype html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport"
              content="width=device-width, initial-scale=1">

        <title>CyberBridge WA Suite V2</title>

        <style>
        body {
            font-family: Arial, sans-serif;
            background: #f2f5f9;
            margin: 0;
            color: #172033;
        }

        header {
            background: #132a46;
            color: white;
            padding: 18px 24px;
        }

        nav {
            background: #fff;
            padding: 12px 24px;
            border-bottom: 1px solid #ddd;
        }

        nav a {
            margin-right: 15px;
            color: #135ca8;
            text-decoration: none;
            font-weight: bold;
            display: inline-block;
            margin-bottom: 8px;
        }

        .wrap {
            max-width: 1100px;
            margin: 22px auto;
            padding: 0 15px;
        }

        .card {
            background: white;
            padding: 18px;
            margin: 12px 0;
            border-radius: 10px;
            box-shadow: 0 1px 5px #ddd;
            overflow-x: auto;
        }

        input, select, textarea {
            padding: 10px;
            width: 100%;
            box-sizing: border-box;
            margin: 5px 0 12px;
            border: 1px solid #bbb;
            border-radius: 5px;
        }

        textarea {
            min-height: 90px;
        }

        button, .btn {
            background: #1769aa;
            color: white;
            padding: 10px 15px;
            border: 0;
            border-radius: 5px;
            cursor: pointer;
        }

        table {
            border-collapse: collapse;
            width: 100%;
            background: white;
            min-width: 500px;
        }

        td, th {
            border-bottom: 1px solid #ddd;
            padding: 9px;
            text-align: left;
        }

        small, .muted {
            color: #667085;
        }

        .grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
            gap: 12px;
        }

        .alert {
            padding: 10px;
            background: #fff2cc;
            border-radius: 6px;
        }

        .success {
            padding: 10px;
            background: #d9f7df;
            border-radius: 6px;
        }
        </style>
    </head>

    <body>
        <header>
            <h2>CyberBridge WA Suite V2</h2>
            <div>
                Universal WhatsApp Business Automation • Marathi + English
            </div>
            <small style="color:#d9e7f7">
                CyberBridge Digital Solutions, Pune
            </small>
        </header>

        <nav>
            <a href="/">Dashboard</a>
            <a href="/businesses">Businesses</a>
            <a href="/contacts">Contacts / CRM</a>
            <a href="/messages">Message Log</a>
            <a href="/campaigns">Campaigns</a>
            <a href="/templates">Auto Reply Templates</a>
            <a href="/import">Import CSV</a>
            <a href="/setup">WhatsApp Setup</a>
        </nav>

        <div class="wrap">
            {% for message in get_flashed_messages() %}
                <div class="success">{{ message }}</div>
            {% endfor %}

            {{ content|safe }}
        </div>
    </body>
    </html>
    """, content=content)


# =========================================================
# DASHBOARD
# =========================================================

@app.route("/")
def home():
    c = db()

    businesses_count = c.execute(
        "SELECT COUNT(*) n FROM businesses"
    ).fetchone()["n"]

    contacts_count = c.execute(
        "SELECT COUNT(*) n FROM contacts"
    ).fetchone()["n"]

    opted_in_count = c.execute(
        "SELECT COUNT(*) n FROM contacts WHERE opt_in=1"
    ).fetchone()["n"]

    messages_count = c.execute(
        "SELECT COUNT(*) n FROM messages"
    ).fetchone()["n"]

    campaigns_count = c.execute(
        "SELECT COUNT(*) n FROM campaigns"
    ).fetchone()["n"]

    recent = c.execute("""
        SELECT *
        FROM messages
        ORDER BY id DESC
        LIMIT 8
    """).fetchall()

    c.close()

    return layout(f"""
    <h2>Dashboard</h2>

    <div class="grid">
        <div class="card">
            <h3>{businesses_count}</h3>
            Businesses
        </div>

        <div class="card">
            <h3>{contacts_count}</h3>
            Contacts
        </div>

        <div class="card">
            <h3>{opted_in_count}</h3>
            Opt-in Contacts
        </div>

        <div class="card">
            <h3>{messages_count}</h3>
            Message Log Entries
        </div>

        <div class="card">
            <h3>{campaigns_count}</h3>
            Campaigns
        </div>
    </div>

    <div class="card">
        <h3>Quick Start</h3>

        <p>
        1. Create business profiles.<br>
        2. Add contacts and record consent.<br>
        3. Set Auto Reply templates.<br>
        4. Create campaigns for opted-in contacts.
        </p>

        <p class="alert">
        Demo mode logs messages only.
        Real WhatsApp delivery requires Cloud API configuration,
        compliant templates and customer consent.
        </p>
    </div>

    <div class="card">
        <h3>Recent Message Log</h3>
        {table(recent, ['created_at', 'kind', 'body', 'status'])}
    </div>
    """)


# =========================================================
# BUSINESS PROFILES
# =========================================================

@app.route("/businesses", methods=["GET", "POST"])
def businesses():
    c = db()

    if request.method == "POST":
        name = esc(request.form.get("name"))
        business_type = esc(request.form.get("type"))

        if not name:
            flash("Business name is required.")
        else:
            c.execute("""
                INSERT INTO businesses
                (name, type, phone, email, intro, price_info, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                name,
                business_type,
                esc(request.form.get("phone")),
                esc(request.form.get("email")),
                esc(request.form.get("intro")),
                esc(request.form.get("price_info")),
                now()
            ))

            c.commit()
            flash("Business profile saved.")

    rows = c.execute("""
        SELECT *
        FROM businesses
        ORDER BY id DESC
    """).fetchall()

    c.close()

    options = "".join(
        f'<option value="{safe(t)}">{safe(t)}</option>'
        for t in BUSINESS_TYPES
    )

    return layout(f"""
    <h2>Business Profiles</h2>

    <div class="card">
        <form method="post">
            <label>Business Name</label>
            <input name="name" required>

            <label>Business Type</label>
            <select name="type">{options}</select>

            <label>Phone</label>
            <input name="phone">

            <label>Email</label>
            <input name="email" type="email">

            <label>Welcome / Intro</label>
            <textarea name="intro"></textarea>

            <label>Price / Service Information</label>
            <textarea name="price_info"></textarea>

            <button>Save Business</button>
        </form>
    </div>

    <div class="card">
        {table(rows, ['id', 'name', 'type', 'phone', 'email'])}
    </div>
    """)


# =========================================================
# BUSINESS DROPDOWN
# =========================================================

def business_options():
    c = db()

    rows = c.execute("""
        SELECT id, name
        FROM businesses
        ORDER BY name
    """).fetchall()

    c.close()

    return "".join(
        f'<option value="{r["id"]}">{safe(r["name"])}</option>'
        for r in rows
    )


# =========================================================
# CONTACTS / CRM
# =========================================================

@app.route("/contacts", methods=["GET", "POST"])
def contacts():
    c = db()

    if request.method == "POST":
        try:
            business_id = int(request.form["business_id"])
            name = esc(request.form["name"])
            phone = esc(request.form["phone"])

            if not name or not phone:
                flash("Name and phone are required.")
            else:
                c.execute("""
                    INSERT OR IGNORE INTO contacts
                    (business_id, name, phone, email, source,
                     tags, opt_in, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    business_id,
                    name,
                    phone,
                    esc(request.form.get("email")),
                    esc(request.form.get("source")),
                    esc(request.form.get("tags")),
                    1 if request.form.get("opt_in") else 0,
                    now()
                ))

                c.commit()
                flash("Contact saved. Duplicate business + phone is ignored.")

        except Exception as e:
            flash("Please check required fields: " + str(e))

    rows = c.execute("""
        SELECT contacts.*, businesses.name AS business
        FROM contacts
        LEFT JOIN businesses
        ON businesses.id = contacts.business_id
        ORDER BY contacts.id DESC
    """).fetchall()

    c.close()

    return layout(f"""
    <h2>Contacts / CRM</h2>

    <div class="card">
        <form method="post">

            <label>Business</label>
            <select name="business_id">
                {business_options()}
            </select>

            <label>Customer Name</label>
            <input name="name" required>

            <label>WhatsApp Phone</label>
            <input name="phone" required placeholder="919876543210">

            <label>Email</label>
            <input name="email" type="email">

            <label>Source</label>
            <select name="source">
                <option>Manual</option>
                <option>Website Enquiry</option>
                <option>Phone Call</option>
                <option>Walk-in</option>
                <option>Referral</option>
                <option>CSV Import</option>
            </select>

            <label>Tags</label>
            <input name="tags" placeholder="lead, price enquiry, customer">

            <label>
                <input type="checkbox" name="opt_in" value="1"
                       style="width:auto">
                Customer has consented to WhatsApp messages (opt-in)
            </label>

            <button>Save Contact</button>
        </form>
    </div>

    <div class="card">
        {table(rows, ['id', 'business', 'name', 'phone',
                      'email', 'source', 'tags', 'opt_in'])}
    </div>
    """)


# =========================================================
# AUTO REPLY TEMPLATES
# =========================================================

@app.route("/templates", methods=["GET", "POST"])
def templates():
    c = db()

    if request.method == "POST":
        keyword = esc(request.form.get("key")).lower()
        body = esc(request.form.get("body"))

        if keyword and body:
            c.execute("""
                INSERT OR REPLACE INTO settings(key, value)
                VALUES (?, ?)
            """, (f"template_{keyword}", body))

            c.commit()
            flash("Template saved.")

    rows = c.execute("""
        SELECT key, value
        FROM settings
        WHERE key LIKE 'template_%'
        ORDER BY key
    """).fetchall()

    c.close()

    return layout("""
    <h2>Auto Reply Templates</h2>

    <div class="card">
        <p>
        Demo keywords: hello, enquiry, price, call,
        missedcall, festival, human, नमस्कार.
        </p>

        <form method="post">
            <label>Keyword / Trigger</label>
            <input name="key" required placeholder="price">

            <label>Reply Message</label>
            <textarea name="body" required></textarea>

            <button>Save Template</button>
        </form>
    </div>
    """ + table(rows, ['key', 'value']) + """
    <div class="card">
        <h3>Test Auto Reply</h3>

        <form method="post" action="/test-reply">
            <label>Incoming Message</label>
            <input name="text" required>

            <button>Test Reply</button>
        </form>
    </div>
    """)


# =========================================================
# TEST AUTO REPLY
# =========================================================

@app.route("/test-reply", methods=["POST"])
def test_reply():
    incoming = esc(request.form.get("text"))
    text = incoming.lower()

    c = db()

    rows = c.execute("""
        SELECT key, value
        FROM settings
        WHERE key LIKE 'template_%'
    """).fetchall()

    reply = ""

    for row in rows:
        keyword = row["key"].replace("template_", "")

        if keyword and keyword in text:
            reply = row["value"]
            break

    if not reply:
        if any(x in text for x in ["price", "किंमत", "दर"]):
            business = c.execute("""
                SELECT price_info
                FROM businesses
                ORDER BY id
                LIMIT 1
            """).fetchone()

            reply = (
                business["price_info"]
                if business
                else "Please contact us for pricing."
            )

        elif any(x in text for x in [
            "hello", "hi", "नमस्कार", "enquiry", "inquiry"
        ]):
            business = c.execute("""
                SELECT intro
                FROM businesses
                ORDER BY id
                LIMIT 1
            """).fetchone()

            reply = (
                business["intro"]
                if business
                else "Thank you for your enquiry."
            )

        else:
            reply = (
                "Thank you for contacting us. "
                "Our team will get back to you. "
                "Reply HUMAN to request an agent."
            )

    c.execute("""
        INSERT INTO messages(kind, body, status, created_at)
        VALUES (?, ?, ?, ?)
    """, (
        "Auto Reply Test",
        reply,
        "DEMO LOGGED",
        now()
    ))

    c.commit()
    c.close()

    return layout(f"""
    <div class="card">
        <h2>Auto Reply Test Result</h2>

        <p><b>Incoming:</b> {safe(incoming)}</p>

        <p><b>Suggested Reply:</b></p>

        <pre>{safe(reply)}</pre>

        <p class="alert">
        Reply tested and logged only.
        Not sent to WhatsApp.
        </p>

        <a href="/templates">Back to Templates</a>
    </div>
    """)


# =========================================================
# CAMPAIGNS
# =========================================================

@app.route("/campaigns", methods=["GET", "POST"])
def campaigns():
    c = db()

    if request.method == "POST":
        try:
            business_id = int(request.form["business_id"])
            title = esc(request.form["title"])
            body = esc(request.form["body"])

            contacts_list = c.execute("""
                SELECT id, name, phone
                FROM contacts
                WHERE business_id = ?
                AND opt_in = 1
            """, (business_id,)).fetchall()

            c.execute("""
                INSERT INTO campaigns
                (business_id, title, body, created_at, status)
                VALUES (?, ?, ?, ?, ?)
            """, (
                business_id,
                title,
                body,
                now(),
                f"Demo logged to {len(contacts_list)} opted-in contacts"
            ))

            for contact in contacts_list:
                c.execute("""
                    INSERT INTO messages
                    (business_id, contact_id, kind, body,
                     status, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    business_id,
                    contact["id"],
                    title,
                    body,
                    "DEMO LOGGED (not sent)",
                    now()
                ))

            c.commit()

            flash(
                f"Campaign demo logged for {len(contacts_list)} opted-in contacts. "
                "No WhatsApp messages were sent."
            )

        except Exception as e:
            flash("Campaign error: " + str(e))

    rows = c.execute("""
        SELECT campaigns.*, businesses.name AS business
        FROM campaigns
        LEFT JOIN businesses
        ON businesses.id = campaigns.business_id
        ORDER BY campaigns.id DESC
    """).fetchall()

    c.close()

    return layout(f"""
    <h2>Campaigns / Bulk Messaging</h2>

    <div class="card">
        <form method="post">

            <label>Business</label>
            <select name="business_id">
                {business_options()}
            </select>

            <label>Campaign Name</label>
            <input name="title" required placeholder="Festival_Wishes">

            <label>Message (Marathi / English)</label>
            <textarea name="body" required></textarea>

            <button>Run Demo Campaign</button>
        </form>

        <p class="alert">
        Demo mode only.
        Live bulk send requires WhatsApp Cloud API,
        approved templates where required, customer opt-in,
        and unsubscribe controls.
        </p>
    </div>

    <div class="card">
        {table(rows, ['id', 'business', 'title', 'body',
                      'created_at', 'status'])}
    </div>
    """)


# =========================================================
# MESSAGE LOG
# =========================================================

@app.route("/messages")
def messages():
    c = db()

    rows = c.execute("""
        SELECT messages.*,
               businesses.name AS business,
               contacts.name AS contact
        FROM messages
        LEFT JOIN businesses
        ON businesses.id = messages.business_id
        LEFT JOIN contacts
        ON contacts.id = messages.contact_id
        ORDER BY messages.id DESC
    """).fetchall()

    c.close()

    return layout(
        "<h2>Message Log</h2>"
        + table(rows, [
            'id', 'business', 'contact', 'kind',
            'body', 'status', 'created_at'
        ])
        + '<p><a href="/export-messages">Export CSV</a></p>'
    )


# =========================================================
# CSV IMPORT
# =========================================================

@app.route("/import", methods=["GET", "POST"])
def import_csv():
    result = ""

    if request.method == "POST":
        file = request.files.get("file")

        try:
            business_id = int(request.form["business_id"])

            if not file:
                result = "Please select a CSV file."

            else:
                stream = io.StringIO(
                    file.stream.read().decode("utf-8-sig")
                )

                reader = csv.DictReader(stream)

                c = db()
                count = 0

                for row in reader:
                    name = esc(row.get("name") or row.get("Name"))
                    phone = esc(row.get("phone") or row.get("Phone"))

                    if name and phone:
                        opt = str(
                            row.get("opt_in")
                            or row.get("OptIn")
                            or ""
                        ).lower() in ["1", "yes", "true", "y"]

                        c.execute("""
                            INSERT OR IGNORE INTO contacts
                            (business_id, name, phone, email,
                             source, tags, opt_in, created_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """, (
                            business_id,
                            name,
                            phone,
                            esc(row.get("email") or row.get("Email")),
                            "CSV Import",
                            esc(row.get("tags") or row.get("Tags")),
                            int(opt),
                            now()
                        ))

                        count += 1

                c.commit()
                c.close()

                result = (
                    f"Imported/processed {count} rows. "
                    "Consent accepted only from explicit opt_in column."
                )

        except Exception as e:
            result = "CSV error: " + str(e)

    return layout(f"""
    <h2>Import Contacts CSV</h2>

    <div class="card">
        <p>
        CSV columns: name, phone, email, tags, opt_in.
        opt_in must contain yes/true/1 only where consent exists.
        </p>

        <form method="post" enctype="multipart/form-data">

            <label>Business</label>
            <select name="business_id">
                {business_options()}
            </select>

            <label>CSV File</label>
            <input type="file" name="file" accept=".csv" required>

            <button>Import</button>
        </form>

        <p>{safe(result)}</p>

        <a href="/sample.csv">Download Sample CSV</a>
    </div>
    """)


# =========================================================
# SAMPLE CSV
# =========================================================

@app.route("/sample.csv")
def sample():
    data = (
        "name,phone,email,tags,opt_in\\n"
        "Sample Customer,919876543210,sample@example.com,lead,yes\\n"
    )

    return data, 200, {
        "Content-Type": "text/csv",
        "Content-Disposition": "attachment; filename=contacts_sample.csv"
    }


# =========================================================
# CSV EXPORT
# =========================================================

@app.route("/export-messages")
def export_messages():
    c = db()

    rows = c.execute("""
        SELECT created_at, kind, body, status
        FROM messages
        ORDER BY id DESC
    """).fetchall()

    c.close()

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "created_at", "kind", "body", "status"
    ])

    writer.writerows([tuple(row) for row in rows])

    return output.getvalue(), 200, {
        "Content-Type": "text/csv",
        "Content-Disposition": "attachment; filename=message_log.csv"
    }


# =========================================================
# WHATSAPP API SETUP
# =========================================================

@app.route("/setup")
def setup():
    return layout("""
    <h2>WhatsApp Cloud API Setup</h2>

    <div class="card">
        <h3>Required for Real Sending</h3>

        <ol>
            <li>Meta Business portfolio and WhatsApp Business Platform access</li>
            <li>WhatsApp Business phone number and Phone Number ID</li>
            <li>Secure access token stored as environment variable</li>
            <li>Public HTTPS webhook URL and verify token</li>
            <li>Approved message templates where required</li>
            <li>Customer opt-in and opt-out / STOP handling</li>
            <li>Messaging policy compliance</li>
        </ol>

        <p>
        Current V2 is a CRM, template and campaign demo.
        It does not yet connect to WhatsApp Cloud API.
        </p>

        <p>
        Call and missed-call automation requires a telephony
        or CRM integration. It cannot detect calls from a
        normal PC app by itself.
        </p>
    </div>

    <div class="card">
        <h3>Run Locally</h3>

        <code>python -m pip install -r requirements.txt</code><br>
        <code>python app.py</code>

        <p>Then open http://127.0.0.1:5000</p>
    </div>
    """)


# =========================================================
# HEALTH CHECK
# =========================================================

@app.route("/health")
def health():
    return {
        "status": "ok",
        "app": "CyberBridge WA Suite V2",
        "mode": "demo"
    }


# =========================================================
# WEBHOOK PLACEHOLDER
# =========================================================

@app.route("/webhook", methods=["GET", "POST"])
def webhook():
    # Placeholder only.
    # Meta verification, signature validation,
    # and real incoming message handling are not implemented yet.

    if request.method == "GET":
        return (
            "Webhook endpoint placeholder. "
            "Configure secure verification before production.",
            200
        )

    return {
        "received": True,
        "note": "Webhook placeholder; not connected to Meta Cloud API."
    }, 200


# =========================================================
# DATABASE INITIALIZATION
# =========================================================

# IMPORTANT:
# Runs when imported by Gunicorn on Render,
# as well as when started locally.

init_db()


# =========================================================
# LOCAL SERVER
# =========================================================

if __name__ == "__main__":
    print("CyberBridge WA Suite V2 running")

    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=False
    )
