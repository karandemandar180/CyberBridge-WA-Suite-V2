from flask import Flask, request, redirect, url_for, render_template_string, flash
import sqlite3
import os
import csv
import io
import datetime
import json
import html
import urllib.request
import urllib.error

# =========================================================
# CYBERBRIDGE WA SUITE V2
# Universal WhatsApp Business Automation
# CyberBridge Digital Solutions, Pune
# =========================================================

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DATABASE_PATH", os.path.join(APP_DIR, "wa_suite_v2.db"))

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-local-demo-key")

# Meta Graph API version can be changed in Render Environment if needed.
WHATSAPP_API_VERSION = os.environ.get("WHATSAPP_API_VERSION", "v23.0")

BUSINESS_TYPES = [
    "General Business", "LegalTech / Advocates", "Cybersecurity / IT",
    "Real Estate", "Education / Coaching", "Clinic / Healthcare",
    "Retail / E-commerce", "Manufacturing", "Hotel / Travel",
    "Dairy / Agriculture", "Freelancer / Consultant", "Other"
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
    business = c.execute("SELECT id FROM businesses LIMIT 1").fetchone()
    if not business:
        c.execute("""
            INSERT INTO businesses (name, type, intro, price_info, created_at)
            VALUES (?, ?, ?, ?, ?)
        """, (
            "CyberBridge Digital Solutions", "Cybersecurity / IT",
            "Welcome to our business. How can we help you?",
            "Please contact us for the latest pricing.", now()
        ))
    c.commit()
    c.close()


# =========================================================
# HELPERS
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
    <html><head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>CyberBridge WA Suite V2</title>
        <style>
        body{font-family:Arial,sans-serif;background:#f2f5f9;margin:0;color:#172033}
        header{background:#132a46;color:white;padding:18px 24px}
        nav{background:#fff;padding:12px 24px;border-bottom:1px solid #ddd}
        nav a{margin-right:15px;color:#135ca8;text-decoration:none;font-weight:bold;
              display:inline-block;margin-bottom:8px}
        .wrap{max-width:1100px;margin:22px auto;padding:0 15px}
        .card{background:white;padding:18px;margin:12px 0;border-radius:10px;
              box-shadow:0 1px 5px #ddd;overflow-x:auto}
        input,select,textarea{padding:10px;width:100%;box-sizing:border-box;margin:5px 0 12px;
              border:1px solid #bbb;border-radius:5px}
        textarea{min-height:90px}
        button,.btn{background:#1769aa;color:white;padding:10px 15px;border:0;
                    border-radius:5px;cursor:pointer}
        table{border-collapse:collapse;width:100%;background:white;min-width:500px}
        td,th{border-bottom:1px solid #ddd;padding:9px;text-align:left}
        small,.muted{color:#667085}
        .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}
        .alert{padding:10px;background:#fff2cc;border-radius:6px}
        .success{padding:10px;background:#d9f7df;border-radius:6px;margin:8px 0}
        .danger{padding:10px;background:#ffe0e0;border-radius:6px}
        </style>
    </head><body>
        <header><h2>CyberBridge WA Suite V2</h2>
        <div>Universal WhatsApp Business Automation • Marathi + English</div>
        <small style="color:#d9e7f7">CyberBridge Digital Solutions, Pune</small></header>
        <nav>
            <a href="/">Dashboard</a>
            <a href="/businesses">Businesses</a>
            <a href="/contacts">Contacts / CRM</a>
            <a href="/messages">Message Log</a>
            <a href="/campaigns">Campaigns</a>
            <a href="/templates">Auto Reply Templates</a>
            <a href="/import">Import CSV</a>
            <a href="/send-test">Real WhatsApp Send Test</a>
            <a href="/setup">WhatsApp Setup</a>
        </nav>
        <div class="wrap">
        {% for message in get_flashed_messages() %}
            <div class="success">{{ message }}</div>
        {% endfor %}
        {{ content|safe }}
        </div>
    </body></html>
    """, content=content)


def business_options(selected=None):
    c = db()
    rows = c.execute("SELECT id, name FROM businesses ORDER BY name").fetchall()
    c.close()
    return "".join(
        f'<option value="{r["id"]}" {"selected" if selected and int(selected)==r["id"] else ""}>{safe(r["name"])}</option>'
        for r in rows
    )


def contact_options():
    c = db()
    rows = c.execute("""
        SELECT contacts.id, contacts.name, contacts.phone, businesses.name AS business
        FROM contacts JOIN businesses ON businesses.id=contacts.business_id
        WHERE contacts.opt_in=1 ORDER BY contacts.id DESC
    """).fetchall()
    c.close()
    if not rows:
        return '<option value="">No opted-in contacts found</option>'
    return "".join(
        f'<option value="{r["id"]}">{safe(r["name"])} — {safe(r["phone"])} ({safe(r["business"])})</option>'
        for r in rows
    )


def normalize_phone(phone):
    """Convert common Indian 10-digit input to country-code format; otherwise retain digits."""
    digits = "".join(ch for ch in str(phone or "") if ch.isdigit())
    if len(digits) == 10:
        digits = "91" + digits
    if not 8 <= len(digits) <= 15:
        raise ValueError("Phone must contain 8–15 digits, including country code.")
    return digits


def whatsapp_send_text(to_phone, body):
    """Send a WhatsApp Cloud API text message. Never returns/exposes the access token."""
    phone_number_id = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    access_token = os.environ.get("WHATSAPP_ACCESS_TOKEN", "").strip()

    if not phone_number_id or not access_token:
        raise RuntimeError("WhatsApp API credentials are missing in Render Environment.")

    url = (
        f"https://graph.facebook.com/{WHATSAPP_API_VERSION}/"
        f"{phone_number_id}/messages"
    )
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": normalize_phone(to_phone),
        "type": "text",
        "text": {"preview_url": False, "body": body}
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, method="POST",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json"
        }
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as response:
            result = json.loads(response.read().decode("utf-8"))
            messages = result.get("messages", [])
            wamid = messages[0].get("id", "") if messages else ""
            return {"ok": True, "message_id": wamid, "response": result}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw)
            error = parsed.get("error", {}).get("message", raw)
        except Exception:
            error = raw
        raise RuntimeError(f"Meta API HTTP {e.code}: {error[:700]}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"Network/API connection error: {str(e.reason)[:300]}")


# =========================================================
# DASHBOARD
# =========================================================

@app.route("/")
def home():
    c = db()
    businesses_count = c.execute("SELECT COUNT(*) n FROM businesses").fetchone()["n"]
    contacts_count = c.execute("SELECT COUNT(*) n FROM contacts").fetchone()["n"]
    opted_in_count = c.execute("SELECT COUNT(*) n FROM contacts WHERE opt_in=1").fetchone()["n"]
    messages_count = c.execute("SELECT COUNT(*) n FROM messages").fetchone()["n"]
    campaigns_count = c.execute("SELECT COUNT(*) n FROM campaigns").fetchone()["n"]
    recent = c.execute("SELECT * FROM messages ORDER BY id DESC LIMIT 8").fetchall()
    c.close()
    api_ready = bool(os.environ.get("WHATSAPP_PHONE_NUMBER_ID") and os.environ.get("WHATSAPP_ACCESS_TOKEN"))
    api_status = "Credentials configured" if api_ready else "API credentials missing"
    return layout(f"""
    <h2>Dashboard</h2>
    <div class="grid">
        <div class="card"><h3>{businesses_count}</h3>Businesses</div>
        <div class="card"><h3>{contacts_count}</h3>Contacts</div>
        <div class="card"><h3>{opted_in_count}</h3>Opt-in Contacts</div>
        <div class="card"><h3>{messages_count}</h3>Message Log Entries</div>
        <div class="card"><h3>{campaigns_count}</h3>Campaigns</div>
    </div>
    <div class="card"><h3>Quick Start</h3>
        <p>1. Create business profiles.<br>2. Add contacts and record consent.<br>
        3. Set Auto Reply templates.<br>4. Create demo campaigns.<br>
        5. Use Real WhatsApp Send Test for an individual opted-in contact.</p>
        <p class="alert">WhatsApp API status: {safe(api_status)}. Campaigns remain demo-only in this version.</p>
    </div>
    <div class="card"><h3>Recent Message Log</h3>{table(recent, ['created_at','kind','body','status'])}</div>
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
                INSERT INTO businesses (name,type,phone,email,intro,price_info,created_at)
                VALUES (?,?,?,?,?,?,?)
            """, (name, business_type, esc(request.form.get("phone")),
                  esc(request.form.get("email")), esc(request.form.get("intro")),
                  esc(request.form.get("price_info")), now()))
            c.commit()
            flash("Business profile saved.")
    rows = c.execute("SELECT * FROM businesses ORDER BY id DESC").fetchall()
    c.close()
    options = "".join(f'<option value="{safe(t)}">{safe(t)}</option>' for t in BUSINESS_TYPES)
    return layout(f"""
    <h2>Business Profiles</h2><div class="card"><form method="post">
    <label>Business Name</label><input name="name" required>
    <label>Business Type</label><select name="type">{options}</select>
    <label>Phone</label><input name="phone">
    <label>Email</label><input name="email" type="email">
    <label>Welcome / Intro</label><textarea name="intro"></textarea>
    <label>Price / Service Information</label><textarea name="price_info"></textarea>
    <button>Save Business</button></form></div>
    <div class="card">{table(rows,['id','name','type','phone','email'])}</div>
    """)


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
                    (business_id,name,phone,email,source,tags,opt_in,created_at)
                    VALUES (?,?,?,?,?,?,?,?)
                """, (business_id, name, phone, esc(request.form.get("email")),
                      esc(request.form.get("source")), esc(request.form.get("tags")),
                      1 if request.form.get("opt_in") else 0, now()))
                c.commit()
                flash("Contact saved. Duplicate business + phone is ignored.")
        except Exception as e:
            flash("Please check required fields: " + str(e))
    rows = c.execute("""
        SELECT contacts.*, businesses.name AS business FROM contacts
        LEFT JOIN businesses ON businesses.id=contacts.business_id
        ORDER BY contacts.id DESC
    """).fetchall()
    c.close()
    return layout(f"""
    <h2>Contacts / CRM</h2><div class="card"><form method="post">
    <label>Business</label><select name="business_id">{business_options()}</select>
    <label>Customer Name</label><input name="name" required>
    <label>WhatsApp Phone</label><input name="phone" required placeholder="919876543210">
    <label>Email</label><input name="email" type="email">
    <label>Source</label><select name="source"><option>Manual</option><option>Website Enquiry</option>
    <option>Phone Call</option><option>Walk-in</option><option>Referral</option><option>CSV Import</option></select>
    <label>Tags</label><input name="tags" placeholder="lead, price enquiry, customer">
    <label><input type="checkbox" name="opt_in" value="1" style="width:auto">
    Customer has consented to WhatsApp messages (opt-in)</label>
    <button>Save Contact</button></form></div>
    <div class="card">{table(rows,['id','business','name','phone','email','source','tags','opt_in'])}</div>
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
            c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES (?,?)",
                      (f"template_{keyword}", body))
            c.commit()
            flash("Template saved.")
    rows = c.execute("SELECT key,value FROM settings WHERE key LIKE 'template_%' ORDER BY key").fetchall()
    c.close()
    return layout("""
    <h2>Auto Reply Templates</h2><div class="card">
    <p>Demo keywords: hello, enquiry, price, call, missedcall, festival, human, नमस्कार.</p>
    <form method="post"><label>Keyword / Trigger</label><input name="key" required placeholder="price">
    <label>Reply Message</label><textarea name="body" required></textarea><button>Save Template</button></form>
    </div>
    """ + table(rows, ['key','value']) + """
    <div class="card"><h3>Test Auto Reply</h3><form method="post" action="/test-reply">
    <label>Incoming Message</label><input name="text" required><button>Test Reply</button>
    </form></div>
    """)


@app.route("/test-reply", methods=["POST"])
def test_reply():
    incoming = esc(request.form.get("text"))
    text = incoming.lower()
    c = db()
    rows = c.execute("SELECT key,value FROM settings WHERE key LIKE 'template_%'").fetchall()
    reply = ""
    for row in rows:
        keyword = row["key"].replace("template_", "")
        if keyword and keyword in text:
            reply = row["value"]
            break
    if not reply:
        if any(x in text for x in ["price","किंमत","दर"]):
            business = c.execute("SELECT price_info FROM businesses ORDER BY id LIMIT 1").fetchone()
            reply = business["price_info"] if business else "Please contact us for pricing."
        elif any(x in text for x in ["hello","hi","नमस्कार","enquiry","inquiry"]):
            business = c.execute("SELECT intro FROM businesses ORDER BY id LIMIT 1").fetchone()
            reply = business["intro"] if business else "Thank you for your enquiry."
        else:
            reply = "Thank you for contacting us. Our team will get back to you. Reply HUMAN to request an agent."
    c.execute("INSERT INTO messages(kind,body,status,created_at) VALUES (?,?,?,?)",
              ("Auto Reply Test", reply, "DEMO LOGGED", now()))
    c.commit()
    c.close()
    return layout(f"""
    <div class="card"><h2>Auto Reply Test Result</h2>
    <p><b>Incoming:</b> {safe(incoming)}</p><p><b>Suggested Reply:</b></p>
    <pre>{safe(reply)}</pre><p class="alert">Reply tested and logged only. Not sent to WhatsApp.</p>
    <a href="/templates">Back to Templates</a></div>
    """)


# =========================================================
# CAMPAIGNS - DEMO ONLY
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
                SELECT id,name,phone FROM contacts WHERE business_id=? AND opt_in=1
            """, (business_id,)).fetchall()
            c.execute("""
                INSERT INTO campaigns (business_id,title,body,created_at,status)
                VALUES (?,?,?,?,?)
            """, (business_id,title,body,now(),f"Demo logged to {len(contacts_list)} opted-in contacts"))
            for contact in contacts_list:
                c.execute("""
                    INSERT INTO messages (business_id,contact_id,kind,body,status,created_at)
                    VALUES (?,?,?,?,?,?)
                """, (business_id,contact["id"],title,body,"DEMO LOGGED (not sent)",now()))
            c.commit()
            flash(f"Campaign demo logged for {len(contacts_list)} opted-in contacts. No WhatsApp messages were sent.")
        except Exception as e:
            flash("Campaign error: " + str(e))
    rows = c.execute("""
        SELECT campaigns.*, businesses.name AS business FROM campaigns
        LEFT JOIN businesses ON businesses.id=campaigns.business_id
        ORDER BY campaigns.id DESC
    """).fetchall()
    c.close()
    return layout(f"""
    <h2>Campaigns / Bulk Messaging</h2><div class="card"><form method="post">
    <label>Business</label><select name="business_id">{business_options()}</select>
    <label>Campaign Name</label><input name="title" required placeholder="Festival_Wishes">
    <label>Message (Marathi / English)</label><textarea name="body" required></textarea>
    <button>Run Demo Campaign</button></form>
    <p class="alert">Demo mode only. Live bulk send is not enabled in this version.
    WhatsApp templates, customer opt-in, unsubscribe controls and policy compliance are required.</p>
    </div><div class="card">{table(rows,['id','business','title','body','created_at','status'])}</div>
    """)


# =========================================================
# REAL WHATSAPP SEND TEST - INDIVIDUAL CONTACT ONLY
# =========================================================

@app.route("/send-test", methods=["GET", "POST"])
def send_test():
    result_html = ""
    if request.method == "POST":
        try:
            contact_id = int(request.form.get("contact_id", "0"))
            body = esc(request.form.get("body"))
            if not body:
                raise ValueError("Message text is required.")
            c = db()
            contact = c.execute("""
                SELECT contacts.*, businesses.name AS business
                FROM contacts JOIN businesses ON businesses.id=contacts.business_id
                WHERE contacts.id=?
            """, (contact_id,)).fetchone()

            if not contact:
                c.close()
                raise ValueError("Contact not found.")
            if not contact["opt_in"]:
                c.close()
                raise ValueError("This contact has no recorded WhatsApp opt-in. Sending blocked.")
            try:
                api_result = whatsapp_send_text(contact["phone"], body)
                status = "SENT TO META | " + (api_result.get("message_id") or "Accepted")
                c.execute("""
                    INSERT INTO messages (business_id,contact_id,kind,body,status,created_at)
                    VALUES (?,?,?,?,?,?)
                """, (contact["business_id"], contact_id, "WhatsApp API Send Test", body, status, now()))
                c.commit()
                c.close()
                result_html = (
                    '<div class="success"><b>Meta accepted the send request.</b><br>'
                    'Message ID: ' + safe(api_result.get("message_id") or "not returned") +
                    '<br>Check the recipient WhatsApp and Meta delivery status. '
                    'API acceptance is not a guarantee of final delivery.</div>'
                )
                flash("WhatsApp API send request accepted and logged.")
            except Exception as api_error:
                err = str(api_error)
                c.execute("""
                    INSERT INTO messages (business_id,contact_id,kind,body,status,created_at)
                    VALUES (?,?,?,?,?,?)
                """, (contact["business_id"], contact_id, "WhatsApp API Send Test", body,
                      "SEND FAILED | " + err[:700], now()))
                c.commit()
                c.close()
                raise RuntimeError(err)
        except Exception as e:
            result_html = '<div class="danger"><b>Send failed / blocked:</b> ' + safe(str(e)) + '</div>'

    api_ready = bool(os.environ.get("WHATSAPP_PHONE_NUMBER_ID") and os.environ.get("WHATSAPP_ACCESS_TOKEN"))
    api_text = "Credentials are configured in environment." if api_ready else "API credentials missing. Configure Render Environment first."
    return layout("""
    <h2>Real WhatsApp Send Test</h2>
    <div class="card"><p class="alert">
    Send a single text message to one CRM contact. Contact must have documented opt-in.
    This is not a bulk sender. Outside WhatsApp's customer service window, a pre-approved
    template may be required; this screen sends a regular text message only.
    Meta test numbers may send only to recipients registered/allowed in Meta's test setup.
    </p>
    """ + result_html + f"""
    <p><b>API Configuration:</b> {safe(api_text)}</p>
    <form method="post">
    <label>Opted-in CRM Contact</label><select name="contact_id" required>{contact_options()}</select>
    <label>Text Message</label><textarea name="body" required maxlength="4000"
      placeholder="Hello! This is a WhatsApp API integration test from CyberBridge WA Suite."></textarea>
    <button>Send Real WhatsApp Test</button>
    </form></div>
    <div class="card"><b>Safety:</b> Do not send unsolicited messages. Verify the recipient's consent
    and test-number recipient allow-list in Meta. The access token is read from server environment
    and is never displayed on this page.</div>
    """)


# =========================================================
# MESSAGE LOG
# =========================================================

@app.route("/messages")
def messages():
    c = db()
    rows = c.execute("""
        SELECT messages.*, businesses.name AS business, contacts.name AS contact
        FROM messages LEFT JOIN businesses ON businesses.id=messages.business_id
        LEFT JOIN contacts ON contacts.id=messages.contact_id
        ORDER BY messages.id DESC
    """).fetchall()
    c.close()
    return layout("<h2>Message Log</h2>" + table(rows, [
        'id','business','contact','kind','body','status','created_at'
    ]) + '<p><a href="/export-messages">Export CSV</a></p>')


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
            if not file or not file.filename:
                result = "Please select a CSV file."
            else:
                stream = io.StringIO(file.stream.read().decode("utf-8-sig"))
                reader = csv.DictReader(stream)
                c = db()
                count = 0
                for row in reader:
                    name = esc(row.get("name") or row.get("Name"))
                    phone = esc(row.get("phone") or row.get("Phone"))
                    if name and phone:
                        opt = str(row.get("opt_in") or row.get("OptIn") or "").lower() in ["1","yes","true","y"]
                        c.execute("""
                            INSERT OR IGNORE INTO contacts
                            (business_id,name,phone,email,source,tags,opt_in,created_at)
                            VALUES (?,?,?,?,?,?,?,?)
                        """, (business_id,name,phone,esc(row.get("email") or row.get("Email")),
                              "CSV Import",esc(row.get("tags") or row.get("Tags")),int(opt),now()))
                        count += 1
                c.commit()
                c.close()
                result = f"Imported/processed {count} rows. Consent accepted only from explicit opt_in column."
        except Exception as e:
            result = "CSV error: " + str(e)
    return layout(f"""
    <h2>Import Contacts CSV</h2><div class="card">
    <p>CSV columns: name, phone, email, tags, opt_in. opt_in must contain yes/true/1 only where consent exists.</p>
    <form method="post" enctype="multipart/form-data">
    <label>Business</label><select name="business_id">{business_options()}</select>
    <label>CSV File</label><input type="file" name="file" accept=".csv" required>
    <button>Import</button></form><p>{safe(result)}</p><a href="/sample.csv">Download Sample CSV</a>
    </div>
    """)


@app.route("/sample.csv")
def sample():
    data = "name,phone,email,tags,opt_in\nSample Customer,919876543210,sample@example.com,lead,yes\n"
    return data, 200, {
        "Content-Type": "text/csv",
        "Content-Disposition": "attachment; filename=contacts_sample.csv"
    }


@app.route("/export-messages")
def export_messages():
    c = db()
    rows = c.execute("SELECT created_at,kind,body,status FROM messages ORDER BY id DESC").fetchall()
    c.close()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["created_at","kind","body","status"])
    writer.writerows([tuple(row) for row in rows])
    return output.getvalue(), 200, {
        "Content-Type": "text/csv",
        "Content-Disposition": "attachment; filename=message_log.csv"
    }


# =========================================================
# WHATSAPP API SETUP / STATUS
# =========================================================

@app.route("/setup")
def setup():
    phone_configured = bool(os.environ.get("WHATSAPP_PHONE_NUMBER_ID"))
    token_configured = bool(os.environ.get("WHATSAPP_ACCESS_TOKEN"))
    return layout(f"""
    <h2>WhatsApp Cloud API Setup</h2><div class="card">
    <h3>Environment Configuration</h3>
    <p>Phone Number ID: {"Configured" if phone_configured else "Missing"}</p>
    <p>Access Token: {"Configured (hidden)" if token_configured else "Missing"}</p>
    <p>Graph API Version: {safe(WHATSAPP_API_VERSION)}</p>
    <p class="alert">Never paste access tokens into chat, screenshots, or source code.
    Use Render Environment Variables only.</p>
    <h3>Real Sending Notes</h3>
    <ol><li>Meta WhatsApp Business Platform access and Phone Number ID</li>
    <li>Access token stored securely in environment variables</li>
    <li>Recipient opted in and allowed for test number if using Meta test number</li>
    <li>Regular text messages generally require an open customer service window; otherwise use an approved template</li>
    <li>Campaigns remain demo-only in this release</li></ol>
    <p>Call and missed-call automation requires a separate telephony or CRM integration.</p>
    </div><div class="card"><h3>Run Locally</h3>
    <code>python -m pip install -r requirements.txt</code><br>
    <code>python app.py</code><p>Then open http://127.0.0.1:5000</p></div>
    """)


@app.route("/health")
def health():
    return {"status":"ok","app":"CyberBridge WA Suite V2","mode":"demo + individual WhatsApp API send test"}


# =========================================================
# WEBHOOK PLACEHOLDER - NOT YET META CONNECTED
# =========================================================

@app.route("/webhook", methods=["GET","POST"])
def webhook():
    if request.method == "GET":
        return "Webhook endpoint placeholder. Meta verification/inbound handling not implemented.", 200
    return {"received":True,"note":"Webhook placeholder; inbound messages are not connected."}, 200


# Initialize DB at import time for Render/Gunicorn
init_db()

if __name__ == "__main__":
    print("CyberBridge WA Suite V2 running")
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT",5000)), debug=False)
