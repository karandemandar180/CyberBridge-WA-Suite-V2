
from flask import Flask, request, redirect, url_for, render_template_string, flash, Response
import sqlite3, os, csv, io, datetime, json, html
from werkzeug.security import generate_password_hash

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(APP_DIR, "wa_suite_v2.db")

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-local-demo-key")

BUSINESS_TYPES = [
    "General Business", "LegalTech / Advocates", "Cybersecurity / IT",
    "Real Estate", "Education / Coaching", "Clinic / Healthcare",
    "Retail / E-commerce", "Manufacturing", "Hotel / Travel",
    "Dairy / Agriculture", "Freelancer / Consultant", "Other"
]


def db():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def esc(s):
    return str(s or "").strip()


def normalize_whatsapp_number(value):
    """Convert a phone number to WhatsApp international format."""
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())

    if digits.startswith("00"):
        digits = digits[2:]

    if len(digits) == 10:
        digits = "91" + digits

    if not (8 <= len(digits) <= 15):
        raise ValueError(
            "Invalid WhatsApp phone number. Include a valid country code."
        )

    return digits


def h(s):
    return html.escape(str(s or ""), quote=True)


def init_db():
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
      UNIQUE(business_id,phone)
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

    CREATE TABLE IF NOT EXISTS ai_business_notes(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      business_id INTEGER NOT NULL,
      category TEXT NOT NULL,
      note TEXT NOT NULL,
      created_at TEXT
    );

    CREATE TABLE IF NOT EXISTS ai_brain_logs(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      business_id INTEGER NOT NULL,
      question TEXT,
      answer TEXT,
      created_at TEXT
    );

    CREATE TABLE IF NOT EXISTS revenue_entries(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      business_id INTEGER NOT NULL,
      contact_id INTEGER,
      entry_type TEXT NOT NULL,
      amount REAL NOT NULL DEFAULT 0,
      title TEXT NOT NULL,
      due_date TEXT DEFAULT '',
      entry_date TEXT DEFAULT '',
      status TEXT DEFAULT 'Recorded',
      notes TEXT DEFAULT '',
      created_at TEXT
    );

    CREATE TABLE IF NOT EXISTS customer_events(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      business_id INTEGER NOT NULL,
      contact_id INTEGER NOT NULL,
      event_type TEXT DEFAULT 'Note',
      event_title TEXT NOT NULL,
      event_detail TEXT DEFAULT '',
      event_date TEXT,
      created_at TEXT
    );

    CREATE TABLE IF NOT EXISTS sales_leads(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      business_id INTEGER NOT NULL,
      contact_id INTEGER,
      lead_title TEXT NOT NULL,
      stage TEXT DEFAULT 'Lead',
      expected_value REAL DEFAULT 0,
      probability INTEGER DEFAULT 10,
      source TEXT DEFAULT 'Manual',
      lost_reason TEXT DEFAULT '',
      next_action TEXT DEFAULT '',
      due_date TEXT DEFAULT '',
      notes TEXT DEFAULT '',
      created_at TEXT,
      updated_at TEXT
    );

    CREATE TABLE IF NOT EXISTS wa_api_config(
      business_id INTEGER PRIMARY KEY,
      phone_number_id TEXT DEFAULT '',
      waba_id TEXT DEFAULT '',
      access_token TEXT DEFAULT '',
      api_version TEXT DEFAULT 'v25.0',
      webhook_verify_token TEXT DEFAULT '',
      updated_at TEXT
    );

    CREATE TABLE IF NOT EXISTS chatbot_knowledge(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      business_id INTEGER NOT NULL,
      keyword TEXT NOT NULL,
      answer TEXT NOT NULL,
      language TEXT DEFAULT 'Both',
      active INTEGER DEFAULT 1,
      created_at TEXT
    );

    CREATE TABLE IF NOT EXISTS saas_users(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      business_id INTEGER NOT NULL,
      full_name TEXT NOT NULL,
      email TEXT NOT NULL UNIQUE,
      password_hash TEXT NOT NULL,
      role TEXT DEFAULT 'Owner',
      active INTEGER DEFAULT 1,
      created_at TEXT
    );
    """)

    # Additive migrations: existing contacts and records are retained.
    for col, definition in [
        ("customer_type", "TEXT DEFAULT 'New'"),
        ("followup_status", "TEXT DEFAULT 'Pending'"),
        ("next_followup", "TEXT DEFAULT ''"),
        ("customer_notes", "TEXT DEFAULT ''"),
        ("last_interaction", "TEXT DEFAULT ''"),
        ("lifetime_value", "REAL DEFAULT 0")
    ]:
        try:
            c.execute(
                f"ALTER TABLE contacts ADD COLUMN {col} {definition}"
            )
        except sqlite3.OperationalError:
            pass

    if not c.execute(
        "SELECT id FROM businesses LIMIT 1"
    ).fetchone():
        c.execute("""
            INSERT INTO businesses(
                name, type, intro, price_info, created_at
            )
            VALUES(?,?,?,?,?)
        """, (
            "CyberBridge Digital Solutions",
            "Cybersecurity / IT",
            "Welcome to our business. How can we help you?",
            "Please contact us for the latest pricing.",
            now()
        ))

    c.commit()
    c.close()


# IMPORTANT:
# Initialize database during module import.
# Render uses Gunicorn, so __main__ is not executed there.
init_db()


def business_options(selected=None):
    c = db()
    rows = c.execute(
        "SELECT id,name FROM businesses ORDER BY name"
    ).fetchall()
    c.close()

    return "".join(
        f'<option value="{r["id"]}" '
        f'{"selected" if r["id"] == selected else ""}>'
        f'{h(r["name"])}</option>'
        for r in rows
    )


def layout(content):
    return render_template_string("""
    <!doctype html>
    <html>
    <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>CyberBridge WA Suite V2</title>

    <style>
    body{
        font-family:Arial,sans-serif;
        background:#f2f5f9;
        margin:0;
        color:#172033
    }
    header{
        background:#132a46;
        color:white;
        padding:18px 24px
    }
    nav{
        background:white;
        padding:12px 24px;
        border-bottom:1px solid #ddd;
        line-height:2.2
    }
    nav a{
        margin-right:12px;
        color:#135ca8;
        text-decoration:none;
        font-weight:bold
    }
    .wrap{
        max-width:1150px;
        margin:22px auto;
        padding:0 15px
    }
    .card{
        background:white;
        padding:18px;
        margin:12px 0;
        border-radius:10px;
        box-shadow:0 1px 5px #ddd
    }
    input,select,textarea{
        padding:10px;
        width:100%;
        box-sizing:border-box;
        margin:5px 0 12px;
        border:1px solid #bbb;
        border-radius:5px
    }
    textarea{min-height:90px}
    button,.btn{
        background:#1769aa;
        color:white;
        padding:10px 15px;
        border:0;
        border-radius:5px;
        cursor:pointer
    }
    table{
        border-collapse:collapse;
        width:100%;
        background:white;
        overflow-wrap:anywhere
    }
    td,th{
        border-bottom:1px solid #ddd;
        padding:9px;
        text-align:left
    }
    .grid{
        display:grid;
        grid-template-columns:repeat(auto-fit,minmax(190px,1fr));
        gap:12px
    }
    .alert{
        padding:10px;
        background:#fff2cc;
        border-radius:6px
    }
    .insight{
        padding:15px;
        margin:10px 0;
        border-radius:8px;
        background:#f3f6fa;
        border-left:5px solid #1769aa
    }
    .warning{border-left-color:#d97706}
    .success{border-left-color:#16803c}
    .metric{
        font-size:27px;
        font-weight:bold;
        color:#1769aa
    }
    .muted{color:#667085}
    .scroll{overflow-x:auto}
    </style>
    </head>

    <body>
    <header>
        <h2>CyberBridge WA Suite V2 + AI Business Brain</h2>
        <div>Universal Business Automation • Marathi + English</div>
    </header>

    <nav>
        <a href="/">Dashboard</a>
        <a href="/businesses">Businesses</a>
        <a href="/contacts">Contacts / CRM</a>
        <a href="/customer-360">Customer 360</a>
        <a href="/followup-intelligence">Follow-ups</a>
        <a href="/messages">Message Log</a>
        <a href="/campaigns">Campaigns</a>
        <a href="/templates">Auto Reply</a>
        <a href="/import">CSV Import</a>
        <a href="/setup">WhatsApp Setup</a>
        <a href="/ai-brain/">AI Brain</a>
        <a href="/revenue-analyzer">Revenue Analyzer</a>
        <a href="/growth-advisor">Growth Advisor</a>
        <a href="/sales-pipeline">Sales Pipeline</a>
        <a href="/whatsapp-live">WhatsApp Live API</a>
        <a href="/business-chatbot">Chatbot</a>
        <a href="/reports-analytics">Reports</a>
        <a href="/saas-accounts">SaaS Accounts</a>
    </nav>

    <div class="wrap">
        {% with msgs=get_flashed_messages() %}
        {% if msgs %}
        <div class="card alert">
            {% for m in msgs %}
            <p>{{m}}</p>
            {% endfor %}
        </div>
        {% endif %}
        {% endwith %}

        {{content|safe}}
    </div>
    </body>
    </html>
    """, content=content)


def table(rows, cols):
    if not rows:
        return "<p>No records yet.</p>"

    out = (
        "<div class='scroll'><table><tr>"
        + "".join(f"<th>{h(x)}</th>" for x in cols)
        + "</tr>"
    )

    for r in rows:
        out += "<tr>" + "".join(
            f"<td>{h(str(r[x] or '')[:300])}</td>"
            for x in cols
        ) + "</tr>"

    return out + "</table></div>"


@app.route("/")
def home():
    c = db()

    vals = [
        c.execute("SELECT COUNT(*) FROM businesses").fetchone()[0],
        c.execute("SELECT COUNT(*) FROM contacts").fetchone()[0],
        c.execute("SELECT COUNT(*) FROM contacts WHERE opt_in=1").fetchone()[0],
        c.execute("SELECT COUNT(*) FROM messages").fetchone()[0],
        c.execute("SELECT COUNT(*) FROM campaigns").fetchone()[0]
    ]

    recent = c.execute("""
        SELECT created_at,kind,body,status
        FROM messages
        ORDER BY id DESC LIMIT 8
    """).fetchall()

    c.close()

    labels = [
        "Businesses", "Contacts", "Opt-in Contacts",
        "Message Logs", "Campaigns"
    ]

    cards = "".join(
        f'<div class="card"><div class="metric">{v}</div>{lab}</div>'
        for v, lab in zip(vals, labels)
    )

    return layout(f"""
    <h2>Dashboard</h2>
    <div class="grid">{cards}</div>

    <div class="card">
        <h3>Quick Start</h3>
        <p>
        1. Add Business Profiles
        2. Add CRM contacts and consent
        3. Create reply templates
        4. Review follow-ups and reports.
        </p>
        <p class="alert">
        Campaigns are demo-log only. Live WhatsApp sending requires
        valid Meta Cloud API credentials, consent and approved
        messaging policies.
        </p>
    </div>

    <div class="card">
        <h3>Recent Message Logs</h3>
        {table(recent,['created_at','kind','body','status'])}
    </div>
    """)


@app.route("/businesses", methods=["GET", "POST"])
def businesses():
    c = db()

    if request.method == "POST":
        name = esc(request.form.get("name"))

        if name:
            c.execute("""
                INSERT INTO businesses(
                    name,type,phone,email,intro,price_info,created_at
                )
                VALUES(?,?,?,?,?,?,?)
            """, (
                name,
                esc(request.form.get("type")) or "Other",
                esc(request.form.get("phone")),
                esc(request.form.get("email")),
                esc(request.form.get("intro")),
                esc(request.form.get("price_info")),
                now()
            ))
            c.commit()
            flash("Business profile saved.")
        else:
            flash("Business name is required.")

    rows = c.execute(
        "SELECT * FROM businesses ORDER BY id DESC"
    ).fetchall()

    c.close()

    opts = "".join(
        f"<option>{h(t)}</option>" for t in BUSINESS_TYPES
    )

    return layout(f"""
    <h2>Business Profiles</h2>

    <div class=card>
    <form method=post>
        <label>Name</label>
        <input name=name required>

        <label>Type</label>
        <select name=type>{opts}</select>

        <label>Phone</label>
        <input name=phone>

        <label>Email</label>
        <input name=email>

        <label>Welcome / Intro</label>
        <textarea name=intro></textarea>

        <label>Price / Service Info</label>
        <textarea name=price_info></textarea>

        <button>Save Business</button>
    </form>
    </div>

    <div class=card>
        {table(rows,['id','name','type','phone','email'])}
    </div>
    """)


@app.route("/contacts", methods=["GET", "POST"])
def contacts():
    c = db()

    if request.method == "POST":
        try:
            c.execute("""
                INSERT OR IGNORE INTO contacts(
                    business_id,name,phone,email,source,tags,opt_in,created_at
                )
                VALUES(?,?,?,?,?,?,?,?)
            """, (
                int(request.form["business_id"]),
                esc(request.form["name"]),
                esc(request.form["phone"]),
                esc(request.form.get("email")),
                esc(request.form.get("source")) or "Manual",
                esc(request.form.get("tags")),
                int(bool(request.form.get("opt_in"))),
                now()
            ))

            c.commit()
            flash("Contact saved (duplicate phone may be ignored).")

        except (ValueError, sqlite3.Error) as e:
            flash("Contact error: " + str(e))

    rows = c.execute("""
        SELECT contacts.*,businesses.name business
        FROM contacts
        LEFT JOIN businesses ON businesses.id=contacts.business_id
        ORDER BY contacts.id DESC
    """).fetchall()

    c.close()

    return layout(f"""
    <h2>Contacts / CRM</h2>

    <div class=card>
    <form method=post>
        <label>Business</label>
        <select name=business_id required>{business_options()}</select>

        <label>Name</label>
        <input name=name required>

        <label>WhatsApp phone (country code)</label>
        <input name=phone required placeholder=919876543210>

        <label>Email</label>
        <input name=email>

        <label>Source</label>
        <select name=source>
            <option>Manual</option>
            <option>Website Enquiry</option>
            <option>Phone Call</option>
            <option>Walk-in</option>
            <option>Referral</option>
            <option>CSV Import</option>
        </select>

        <label>Tags</label>
        <input name=tags>

        <label>
            <input type=checkbox name=opt_in value=1 style="width:auto">
            Customer WhatsApp Consent recorded
        </label>

        <button>Save Contact</button>
    </form>
    </div>

    <div class=card>
        {table(rows,[
            'id','business','name','phone','email','source','tags',
            'opt_in','customer_type','followup_status'
        ])}
    </div>
    """)


@app.route("/templates", methods=["GET", "POST"])
def templates():
    c = db()

    if request.method == "POST":
        k = esc(request.form.get("key")).lower()

        if k:
            c.execute(
                "INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)",
                (f"template_{k}", esc(request.form.get("body")))
            )
            c.commit()
            flash("Template saved.")

    rows = c.execute("""
        SELECT key,value FROM settings
        WHERE key LIKE 'template_%'
    """).fetchall()

    c.close()

    return layout(f"""
    <h2>Auto Reply Templates</h2>

    <div class=card>
        <form method=post>
            <label>Keyword</label>
            <input name=key required>

            <label>Reply</label>
            <textarea name=body required></textarea>

            <button>Save Template</button>
        </form>

        <h3>Test Reply</h3>
        <form method=post action=/test-reply>
            <input name=text required placeholder="Customer message">
            <button>Test</button>
        </form>
    </div>

    {table(rows,['key','value'])}
    """)


@app.route("/test-reply", methods=["POST"])
def test_reply():
    incoming = esc(request.form.get("text")).lower()

    c = db()

    rows = c.execute("""
        SELECT key,value FROM settings
        WHERE key LIKE 'template_%'
    """).fetchall()

    reply = next(
        (
            r["value"] for r in rows
            if r["key"][9:] and r["key"][9:] in incoming
        ),
        ""
    )

    if not reply:
        b = c.execute("""
            SELECT intro,price_info FROM businesses
            ORDER BY id LIMIT 1
        """).fetchone()

        if any(x in incoming for x in ["price", "किंमत", "दर"]):
            reply = b["price_info"] if b else "Please contact us for pricing."

        elif any(x in incoming for x in [
            "hello", "hi", "नमस्कार", "enquiry", "inquiry"
        ]):
            reply = b["intro"] if b else "Thank you for your enquiry."

        else:
            reply = "Thank you for contacting us. Our team will get back to you."

    c.execute("""
        INSERT INTO messages(kind,body,status,created_at)
        VALUES(?,?,?,?)
    """, ("Auto Reply Test", reply, "DEMO LOGGED", now()))

    c.commit()
    c.close()

    return layout(f"""
    <div class=card>
        <h2>Reply Preview</h2>
        <p><b>Incoming:</b> {h(incoming)}</p>
        <pre>{h(reply)}</pre>
        <p class=alert>Demo only; not sent to WhatsApp.</p>
        <a href=/templates>Back</a>
    </div>
    """)


@app.route("/campaigns", methods=["GET", "POST"])
def campaigns():
    c = db()

    if request.method == "POST":
        bid = int(request.form["business_id"])
        title = esc(request.form["title"])
        body = esc(request.form["body"])

        people = c.execute(
            "SELECT id FROM contacts WHERE business_id=? AND opt_in=1",
            (bid,)
        ).fetchall()

        c.execute("""
            INSERT INTO campaigns(
                business_id,title,body,created_at,status
            )
            VALUES(?,?,?,?,?)
        """, (
            bid, title, body, now(),
            f"Demo logged to {len(people)} opted-in contacts"
        ))

        for p in people:
            c.execute("""
                INSERT INTO messages(
                    business_id,contact_id,kind,body,status,created_at
                )
                VALUES(?,?,?,?,?,?)
            """, (
                bid, p["id"], title, body,
                "DEMO LOGGED (not sent)", now()
            ))

        c.commit()
        flash(f"Demo campaign logged for {len(people)} opted-in contacts.")

    rows = c.execute("""
        SELECT campaigns.*,businesses.name business
        FROM campaigns
        LEFT JOIN businesses ON businesses.id=campaigns.business_id
        ORDER BY campaigns.id DESC
    """).fetchall()

    c.close()

    return layout(f"""
    <h2>Campaigns</h2>

    <div class=card>
        <form method=post>
            <label>Business</label>
            <select name=business_id>{business_options()}</select>

            <label>Campaign Title</label>
            <input name=title required>

            <label>Message</label>
            <textarea name=body required></textarea>

            <button>Run Demo Campaign</button>
        </form>

        <p class=alert>
        Demo only. This page logs campaign records; it does not send messages.
        </p>
    </div>

    {table(rows,['id','business','title','body','created_at','status'])}
    """)


@app.route("/messages")
def messages():
    c = db()

    rows = c.execute("""
        SELECT m.*,b.name business,co.name contact
        FROM messages m
        LEFT JOIN businesses b ON b.id=m.business_id
        LEFT JOIN contacts co ON co.id=m.contact_id
        ORDER BY m.id DESC
    """).fetchall()

    c.close()

    return layout(
        "<h2>Message Log</h2>"
        + table(rows,[
            'id','business','contact','kind','body','status','created_at'
        ])
        + "<p><a href=/export-messages>Export CSV</a></p>"
    )


@app.route("/import", methods=["GET", "POST"])
def import_csv():
    result = ""

    if request.method == "POST":
        f = request.files.get("file")

        try:
            if not f:
                raise ValueError("Choose a CSV file.")

            bid = int(request.form["business_id"])

            reader = csv.DictReader(
                io.StringIO(f.stream.read().decode("utf-8-sig"))
            )

            c = db()
            count = 0

            for r in reader:
                name = esc(r.get("name") or r.get("Name"))
                phone = esc(r.get("phone") or r.get("Phone"))

                if name and phone:
                    opt = str(
                        r.get("opt_in") or r.get("OptIn") or ""
                    ).lower() in ("1", "yes", "true", "y")

                    c.execute("""
                        INSERT OR IGNORE INTO contacts(
                            business_id,name,phone,email,source,
                            tags,opt_in,created_at
                        )
                        VALUES(?,?,?,?,?,?,?,?)
                    """, (
                        bid, name, phone,
                        esc(r.get("email") or r.get("Email")),
                        "CSV Import",
                        esc(r.get("tags") or r.get("Tags")),
                        int(opt), now()
                    ))

                    count += 1

            c.commit()
            c.close()

            result = f"Processed {count} valid rows."

        except Exception as e:
            result = "CSV error: " + str(e)

    return layout(f"""
    <h2>Import Contacts CSV</h2>

    <div class=card>
        <p>Columns: name, phone, email, tags, opt_in</p>

        <form method=post enctype=multipart/form-data>
            <label>Business</label>
            <select name=business_id>{business_options()}</select>

            <label>CSV file</label>
            <input type=file name=file accept=.csv required>

            <button>Import</button>
        </form>

        <p>{h(result)}</p>
        <a href=/sample.csv>Download sample CSV</a>
    </div>
    """)


@app.route("/sample.csv")
def sample():
    return Response(
        "name,phone,email,tags,opt_in\n"
        "Sample Customer,919876543210,sample@example.com,lead,yes\n",
        mimetype="text/csv",
        headers={
            "Content-Disposition":
            "attachment; filename=contacts_sample.csv"
        }
    )


@app.route("/export-messages")
def export_messages():
    c = db()

    rows = c.execute("""
        SELECT created_at,kind,body,status
        FROM messages ORDER BY id DESC
    """).fetchall()

    c.close()

    out = io.StringIO()
    w = csv.writer(out)

    w.writerow(["created_at", "kind", "body", "status"])
    w.writerows([tuple(r) for r in rows])

    return Response(
        out.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition":
            "attachment; filename=message_log.csv"
        }
    )


@app.route("/setup")
def setup():
    return layout("""
    <h2>WhatsApp Cloud API Setup</h2>

    <div class=card>
        <p>
        Required: Meta Business Portfolio, WhatsApp Cloud API,
        registered sender, Phone Number ID, access token,
        HTTPS webhook, permissions and customer opt-in.
        </p>

        <p>
        This app has a live text-send module, but webhook verification,
        approved templates, token security and production access controls
        require configuration and hardening.
        </p>

        <p><code>python -m pip install flask requests</code></p>
        <p><code>python app.py</code></p>
        <p>Open http://127.0.0.1:5000</p>
    </div>
    """)


def ai_stats(c, bid):
    result = {}

    queries = {
        "contacts": "SELECT COUNT(*) FROM contacts WHERE business_id=?",
        "opt_in": "SELECT COUNT(*) FROM contacts WHERE business_id=? AND opt_in=1",
        "messages": "SELECT COUNT(*) FROM messages WHERE business_id=?",
        "campaigns": "SELECT COUNT(*) FROM campaigns WHERE business_id=?"
    }

    for key, query in queries.items():
        result[key] = c.execute(query, (bid,)).fetchone()[0]

    result["recent"] = c.execute("""
        SELECT COUNT(*) FROM messages
        WHERE business_id=? AND created_at>=?
    """, (
        bid,
        (
            datetime.datetime.now() -
            datetime.timedelta(days=7)
        ).strftime("%Y-%m-%d %H:%M:%S")
    )).fetchone()[0]

    return result


def insight_list(s):
    items = []

    if not s["contacts"]:
        items.append((
            "warning",
            "Customer Database Empty",
            "ग्राहकांची माहिती CRM मध्ये जोडा."
        ))

    if s["contacts"] > s["opt_in"]:
        items.append((
            "warning",
            "Consent Coverage",
            f'{s["contacts"]-s["opt_in"]} contacts साठी marketing consent नोंद नाही.'
        ))

    if not s["opt_in"] and s["contacts"]:
        items.append((
            "warning",
            "No Opt-in Contacts",
            "Marketing messages आधी स्पष्ट consent नोंदवा."
        ))

    if not s["campaigns"]:
        items.append((
            "info",
            "Campaign Opportunity",
            "योग्य ग्राहकांसाठी लहान consent-based campaign तयार करा."
        ))

    if not s["messages"]:
        items.append((
            "info",
            "Messaging Activity",
            "Message logs उपलब्ध नाहीत."
        ))

    if not s["recent"] and s["messages"]:
        items.append((
            "warning",
            "Low Recent Activity",
            "गेल्या 7 दिवसांतील ग्राहक संपर्क तपासा."
        ))

    if s["recent"]:
        items.append((
            "success",
            "Recent Activity",
            f'गेल्या 7 दिवसांत {s["recent"]} message logs.'
        ))

    return items


@app.route("/ai-brain/")
def ai_dashboard():
    c = db()

    bs = c.execute(
        "SELECT id,name,type FROM businesses ORDER BY name"
    ).fetchall()

    bid = request.args.get("business_id", type=int)

    if not bs:
        c.close()
        return layout("<h2>AI Business Brain</h2><p>Add a business first.</p>")

    if bid not in [b["id"] for b in bs]:
        bid = bs[0]["id"]

    s = ai_stats(c, bid)
    c.close()

    score = 20 * sum(
        bool(s[k])
        for k in ["contacts", "opt_in", "messages", "campaigns", "recent"]
    )

    ins = "".join(
        f'<div class="insight {h(t)}">'
        f'<h3>{h(title)}</h3><p>{h(d)}</p></div>'
        for t, title, d in insight_list(s)
    )

    return layout(f"""
    <h2>AI Business Brain</h2>

    <div class=card>
        <form>
            <label>Business</label>
            <select name=business_id>{business_options(bid)}</select>
            <button>Analyze</button>
        </form>

        <p class=muted>
        Rule-based intelligence using stored app records, not generative AI.
        </p>
    </div>

    <div class=grid>
        {''.join(
            f'<div class=card><div class=metric>{s[k]}</div>{lab}</div>'
            for k, lab in [
                ('contacts','Contacts'),
                ('opt_in','Opt-ins'),
                ('messages','Message Logs'),
                ('campaigns','Campaigns'),
                ('recent','Last 7 Days')
            ]
        )}

        <div class=card>
            <div class=metric>{score}/100</div>
            Activity Indicator
        </div>
    </div>

    <div class=card>
        <h2>Business Insights</h2>
        {ins}
    </div>
    """)


@app.route("/customer-360", methods=["GET", "POST"])
def customer_360():
    c = db()

    if request.method == "POST":
        cid = int(request.form.get("contact_id") or 0)
        action = request.form.get("action", "profile")

        row = c.execute(
            "SELECT id,business_id FROM contacts WHERE id=?",
            (cid,)
        ).fetchone()

        if not row:
            c.close()
            flash("Customer not found.")
            return redirect(url_for("customer_360"))

        bid = row["business_id"]

        if action == "profile":
            try:
                ltv = max(
                    0,
                    float(request.form.get("lifetime_value") or 0)
                )
            except ValueError:
                ltv = 0

            c.execute("""
                UPDATE contacts
                SET customer_type=?,
                    followup_status=?,
                    next_followup=?,
                    customer_notes=?,
                    lifetime_value=?,
                    last_interaction=?
                WHERE id=?
            """, (
                esc(request.form.get("customer_type")) or "Regular",
                esc(request.form.get("followup_status")) or "Pending",
                esc(request.form.get("next_followup")),
                esc(request.form.get("customer_notes")),
                ltv,
                esc(request.form.get("last_interaction")) or now(),
                cid
            ))

            title = "Customer 360 profile updated"
            detail = "Profile fields updated."

        else:
            title = esc(request.form.get("event_title"))
            detail = esc(request.form.get("event_detail"))

            if title:
                c.execute("""
                    INSERT INTO customer_events(
                        business_id,contact_id,event_type,event_title,
                        event_detail,event_date,created_at
                    )
                    VALUES(?,?,?,?,?,?,?)
                """, (
                    bid, cid,
                    esc(request.form.get("event_type")) or "Note",
                    title, detail,
                    esc(request.form.get("event_date")) or now(),
                    now()
                ))

            c.execute(
                "UPDATE contacts SET last_interaction=? WHERE id=?",
                (now(), cid)
            )

            title = title or "Interaction added"

        c.execute("""
            INSERT INTO customer_events(
                business_id,contact_id,event_type,event_title,
                event_detail,event_date,created_at
            )
            VALUES(?,?,?,?,?,?,?)
        """, (
            bid, cid, "Profile/History",
            title, detail, now(), now()
        ))

        c.commit()
        c.close()

        flash("Customer record updated.")

        return redirect(url_for(
            "customer_360",
            business_id=bid,
            contact_id=cid
        ))

    bs = c.execute(
        "SELECT id,name FROM businesses ORDER BY name"
    ).fetchall()

    bid = (
        request.args.get("business_id", type=int)
        or (bs[0]["id"] if bs else None)
    )

    cid = request.args.get("contact_id", type=int)

    rows = c.execute("""
        SELECT contacts.*,businesses.name business
        FROM contacts
        LEFT JOIN businesses ON businesses.id=contacts.business_id
        WHERE contacts.business_id=?
        ORDER BY contacts.name
    """, (bid,)).fetchall() if bid else []

    profile = next(
        (r for r in rows if r["id"] == cid),
        rows[0] if rows else None
    )

    events = c.execute("""
        SELECT * FROM customer_events
        WHERE contact_id=?
        ORDER BY id DESC LIMIT 100
    """, (profile["id"],)).fetchall() if profile else []

    c.close()

    directory = (
        "<table><tr><th>Name</th><th>Phone</th>"
        "<th>Category</th><th>Status</th><th>Next Date</th></tr>"
        +
        "".join(
            f'<tr><td><a href="/customer-360?business_id={r["business_id"]}&contact_id={r["id"]}">{h(r["name"])}</a></td>'
            f'<td>{h(r["phone"])}</td>'
            f'<td>{h(r["customer_type"])}</td>'
            f'<td>{h(r["followup_status"])}</td>'
            f'<td>{h(r["next_followup"])}</td></tr>'
            for r in rows
        )
        +
        "</table>"
    )

    profile_html = ""

    if profile:
        p = profile

        profile_html = f"""
        <div class=card>
            <h3>Customer Profile: {h(p['name'])}</h3>
            <p>
                {h(p['phone'])} • {h(p['email'])}
                • Opt-in: {p['opt_in']}
            </p>

            <form method=post>
                <input type=hidden name=action value=profile>
                <input type=hidden name=contact_id value={p['id']}>

                <label>Customer Category</label>
                <select name=customer_type>
                    {''.join(
                        f'<option {"selected" if p["customer_type"]==x else ""}>{x}</option>'
                        for x in ["New","Regular","VIP","Lead","Inactive"]
                    )}
                </select>

                <label>Follow-up Status</label>
                <select name=followup_status>
                    {''.join(
                        f'<option {"selected" if p["followup_status"]==x else ""}>{x}</option>'
                        for x in [
                            "Pending","Contacted","Interested",
                            "Converted","Not Interested","No Response"
                        ]
                    )}
                </select>

                <label>Next Follow-up</label>
                <input type=date name=next_followup
                    value="{h(p['next_followup'])}">

                <label>Lifetime Value ₹</label>
                <input type=number min=0 step=.01
                    name=lifetime_value value="{p['lifetime_value'] or 0}">

                <label>Notes</label>
                <textarea name=customer_notes>{h(p['customer_notes'])}</textarea>

                <label>Last Interaction</label>
                <input name=last_interaction
                    value="{h(p['last_interaction'])}">

                <button>Save Profile</button>
            </form>
        </div>

        <div class=card>
            <h3>Add Interaction</h3>

            <form method=post>
                <input type=hidden name=action value=event>
                <input type=hidden name=contact_id value={p['id']}>

                <label>Type</label>
                <select name=event_type>
                    {''.join(
                        f'<option>{x}</option>'
                        for x in [
                            "Enquiry","Call","WhatsApp","Meeting",
                            "Purchase","Payment","Complaint",
                            "Follow-up","Note"
                        ]
                    )}
                </select>

                <label>Title</label>
                <input name=event_title required>

                <label>Details</label>
                <textarea name=event_detail></textarea>

                <label>Date</label>
                <input name=event_date>

                <button>Add Interaction</button>
            </form>
        </div>

        <div class=card>
            <h3>Timeline</h3>
            {table(events,[
                'event_date','event_type','event_title','event_detail'
            ])}
        </div>
        """

    return layout(
        "<h2>Customer 360 CRM</h2>"
        f"""
        <div class=card>
            <form>
                <label>Business</label>
                <select name=business_id>{business_options(bid)}</select>
                <button>View</button>
            </form>
        </div>

        <div class=card>{directory}</div>
        {profile_html}
        """
    )


@app.route("/followup-intelligence", methods=["GET", "POST"])
def followup_intelligence():
    c = db()

    bs = c.execute(
        "SELECT id,name FROM businesses ORDER BY name"
    ).fetchall()

    bid = (
        request.values.get("business_id", type=int)
        or (bs[0]["id"] if bs else None)
    )

    if request.method == "POST":
        cid = int(request.form.get("contact_id") or 0)

        row = c.execute(
            "SELECT id,business_id,name FROM contacts WHERE id=?",
            (cid,)
        ).fetchone()

        if row:
            st = esc(request.form.get("followup_status")) or "Pending"
            nd = esc(request.form.get("next_followup"))

            c.execute("""
                UPDATE contacts
                SET followup_status=?,next_followup=?,last_interaction=?
                WHERE id=?
            """, (st, nd, now(), cid))

            c.execute("""
                INSERT INTO customer_events(
                    business_id,contact_id,event_type,event_title,
                    event_detail,event_date,created_at
                )
                VALUES(?,?,?,?,?,?,?)
            """, (
                row["business_id"], cid, "Follow-up",
                "Follow-up updated",
                f"Status {st}; date {nd}",
                now(), now()
            ))

            c.commit()
            flash("Follow-up updated.")

        return redirect(url_for(
            "followup_intelligence",
            business_id=bid
        ))

    today = datetime.date.today().isoformat()

    rows = c.execute("""
        SELECT * FROM contacts
        WHERE business_id=?
        ORDER BY
        CASE
            WHEN next_followup < ? THEN 0
            WHEN next_followup = ? THEN 1
            ELSE 2
        END,
        next_followup,name
    """, (bid, today, today)).fetchall() if bid else []

    overdue = [
        r for r in rows
        if r["next_followup"]
        and r["next_followup"] < today
        and r["followup_status"] not in ("Converted", "Not Interested")
    ]

    due = [
        r for r in rows
        if r["next_followup"] == today
        and r["followup_status"] not in ("Converted", "Not Interested")
    ]

    cards = "".join(
        f"""
        <div class=card>
            <h3>{h(r['name'])} — {h(r['phone'])}</h3>

            <p>
                Status: {h(r['followup_status'])}
                | Date: {h(r['next_followup'] or 'Not scheduled')}
            </p>

            <textarea readonly>{h(
                'नमस्कार '+r['name']+
                ', आपणास पुढील माहिती किंवा मदत हवी असल्यास कळवा.\\n\\n'
                'Hello '+r['name']+
                ', let us know if you need any further information or assistance.'
            )}</textarea>

            <form method=post>
                <input type=hidden name=business_id value="{bid}">
                <input type=hidden name=contact_id value="{r['id']}">

                <label>Status</label>
                <select name=followup_status>
                    {''.join(
                        f'<option {"selected" if r["followup_status"]==x else ""}>{x}</option>'
                        for x in [
                            "Pending","Contacted","Interested",
                            "Converted","Not Interested","No Response"
                        ]
                    )}
                </select>

                <label>Next date</label>
                <input type=date name=next_followup
                    value="{h(r['next_followup'])}">

                <button>Save</button>
            </form>
        </div>
        """
        for r in rows
    )

    c.close()

    return layout(f"""
    <h2>Follow-up Intelligence</h2>

    <div class=card>
        <form>
            <label>Business</label>
            <select name=business_id>{business_options(bid)}</select>
            <button>View</button>
        </form>
    </div>

    <div class=grid>
        <div class=card>
            <div class=metric>{len(rows)}</div>Customers
        </div>
        <div class=card>
            <div class=metric>{len(overdue)}</div>Overdue
        </div>
        <div class=card>
            <div class=metric>{len(due)}</div>Due Today
        </div>
    </div>

    <p class=alert>
        Draft suggestions only. Confirm consent before sending marketing messages.
    </p>

    {cards or '<div class=card>No contacts yet.</div>'}
    """)


@app.route("/revenue-analyzer", methods=["GET", "POST"])
def revenue_analyzer():
    c = db()

    bs = c.execute(
        "SELECT id,name FROM businesses ORDER BY name"
    ).fetchall()

    bid = (
        request.values.get("business_id", type=int)
        or (bs[0]["id"] if bs else None)
    )

    if request.method == "POST":
        try:
            b = int(request.form.get("business_id") or bid)
            typ = esc(request.form.get("entry_type"))
            amt = float(request.form.get("amount") or 0)
            title = esc(request.form.get("title"))

            if (
                typ not in [
                    "Revenue", "Payment Received", "Pending Payment",
                    "Expense", "Lost Lead"
                ]
                or amt < 0
                or not title
            ):
                raise ValueError("Invalid type, amount or title.")

            c.execute("""
                INSERT INTO revenue_entries(
                    business_id,contact_id,entry_type,amount,title,
                    due_date,entry_date,status,notes,created_at
                )
                VALUES(?,?,?,?,?,?,?,?,?,?)
            """, (
                b,
                request.form.get("contact_id") or None,
                typ, amt, title,
                esc(request.form.get("due_date")),
                esc(request.form.get("entry_date"))
                or datetime.date.today().isoformat(),
                esc(request.form.get("status")) or "Recorded",
                esc(request.form.get("notes")),
                now()
            ))

            c.commit()
            flash("Financial record saved.")
            c.close()

            return redirect(url_for(
                "revenue_analyzer",
                business_id=b
            ))

        except (ValueError, sqlite3.Error) as e:
            c.rollback()
            flash("Could not save: " + str(e))

    rows = c.execute("""
        SELECT r.*,co.name customer
        FROM revenue_entries r
        LEFT JOIN contacts co ON co.id=r.contact_id
        WHERE r.business_id=?
        ORDER BY r.id DESC LIMIT 250
    """, (bid,)).fetchall() if bid else []

    rev = sum(
        r["amount"] for r in rows
        if r["entry_type"] in ("Revenue", "Payment Received")
    )

    pending = sum(
        r["amount"] for r in rows
        if r["entry_type"] == "Pending Payment"
        and r["status"] not in ("Paid", "Closed")
    )

    exp = sum(
        r["amount"] for r in rows
        if r["entry_type"] == "Expense"
    )

    lost = sum(
        1 for r in rows if r["entry_type"] == "Lost Lead"
    )

    cs = c.execute("""
        SELECT id,name,phone FROM contacts
        WHERE business_id=? ORDER BY name
    """, (bid,)).fetchall() if bid else []

    c.close()

    opts = '<option value="">-- none --</option>' + "".join(
        f'<option value="{x["id"]}">'
        f'{h(x["name"])} ({h(x["phone"])})</option>'
        for x in cs
    )

    rowhtml = "".join(
        f'<tr><td>{h(r["entry_date"])}</td>'
        f'<td>{h(r["entry_type"])}</td>'
        f'<td>{h(r["title"])}</td>'
        f'<td>₹{r["amount"]:,.2f}</td>'
        f'<td>{h(r["customer"])}</td>'
        f'<td>{h(r["status"])}</td>'
        f'<td>{h(r["due_date"])}</td>'
        f'<td>{h(r["notes"])}</td></tr>'
        for r in rows
    )

    return layout(f"""
    <h2>Revenue & Leakage Analyzer</h2>

    <div class=card>
        <form>
            <label>Business</label>
            <select name=business_id>{business_options(bid)}</select>
            <button>View</button>
        </form>
    </div>

    <div class=grid>
        {''.join(
            f'<div class=card><div class=metric>{v}</div>{lab}</div>'
            for v, lab in [
                (f"₹{rev:,.2f}", "Revenue / Payments"),
                (f"₹{pending:,.2f}", "Pending"),
                (f"₹{exp:,.2f}", "Expenses"),
                (f"₹{rev-exp:,.2f}", "Revenue minus Expenses"),
                (lost, "Lost Leads")
            ]
        )}
    </div>

    <div class=card>
        <h3>Add Record</h3>

        <form method=post>
            <input type=hidden name=business_id value="{bid}">

            <label>Type</label>
            <select name=entry_type>
                {''.join(
                    f'<option>{x}</option>'
                    for x in [
                        "Revenue", "Payment Received",
                        "Pending Payment", "Expense", "Lost Lead"
                    ]
                )}
            </select>

            <label>Amount ₹</label>
            <input type=number min=0 step=.01
                name=amount value=0 required>

            <label>Title / Reason</label>
            <input name=title required>

            <label>Customer</label>
            <select name=contact_id>{opts}</select>

            <label>Date</label>
            <input type=date name=entry_date
                value="{datetime.date.today().isoformat()}">

            <label>Due Date</label>
            <input type=date name=due_date>

            <label>Status</label>
            <select name=status>
                {''.join(
                    f'<option>{x}</option>'
                    for x in [
                        "Recorded","Unpaid","Paid","Overdue","Closed","Lost"
                    ]
                )}
            </select>

            <label>Notes</label>
            <textarea name=notes></textarea>

            <button>Save Record</button>
        </form>
    </div>

    <div class=card>
        <h3>Ledger</h3>
        <div class=scroll>
            <table>
                <tr>
                    <th>Date</th><th>Type</th><th>Title</th>
                    <th>Amount</th><th>Customer</th><th>Status</th>
                    <th>Due</th><th>Notes</th>
                </tr>
                {rowhtml or '<tr><td colspan=8>No records yet.</td></tr>'}
            </table>
        </div>
    </div>

    <p class=alert>
        Manual-entry summary only, not audited financials or bank synced data.
    </p>
    """)


@app.route("/growth-advisor")
def growth_advisor():
    c = db()

    bs = c.execute(
        "SELECT id,name FROM businesses ORDER BY name"
    ).fetchall()

    bid = (
        request.args.get("business_id", type=int)
        or (bs[0]["id"] if bs else None)
    )

    s = {
        "contacts": 0,
        "opt": 0,
        "messages": 0,
        "campaigns": 0,
        "revenue": 0,
        "pending": 0,
        "expenses": 0,
        "lost": 0
    }

    if bid:
        s["contacts"] = c.execute(
            "SELECT COUNT(*) FROM contacts WHERE business_id=?",
            (bid,)
        ).fetchone()[0]

        s["opt"] = c.execute(
            "SELECT COUNT(*) FROM contacts WHERE business_id=? AND opt_in=1",
            (bid,)
        ).fetchone()[0]

        s["messages"] = c.execute(
            "SELECT COUNT(*) FROM messages WHERE business_id=?",
            (bid,)
        ).fetchone()[0]

        s["campaigns"] = c.execute(
            "SELECT COUNT(*) FROM campaigns WHERE business_id=?",
            (bid,)
        ).fetchone()[0]

        for k, q in [
            (
                "revenue",
                "entry_type IN ('Revenue','Payment Received')"
            ),
            (
                "pending",
                "entry_type='Pending Payment' AND status IN ('Unpaid','Overdue')"
            ),
            (
                "expenses",
                "entry_type='Expense'"
            )
        ]:
            s[k] = c.execute(
                f"""
                SELECT COALESCE(SUM(amount),0)
                FROM revenue_entries
                WHERE business_id=? AND {q}
                """,
                (bid,)
            ).fetchone()[0]

        s["lost"] = c.execute("""
            SELECT COUNT(*) FROM revenue_entries
            WHERE business_id=? AND entry_type='Lost Lead'
        """, (bid,)).fetchone()[0]

    c.close()

    score = (
        min(25, s["contacts"] * 5)
        + min(20, s["opt"] * 5)
        + min(20, s["messages"] * 2)
        + min(15, s["campaigns"] * 5)
        + (20 if s["revenue"] > 0 else 0)
    )

    advice = []

    if not s["contacts"]:
        advice.append((
            "warning",
            "Lead Generation",
            "CRM मध्ये योग्य ग्राहक व leads नोंदवा."
        ))

    elif not s["opt"]:
        advice.append((
            "warning",
            "Consent",
            "Marketing messages आधी स्पष्ट consent नोंदवा."
        ))

    else:
        advice.append((
            "success",
            "Customer Base",
            f'{s["contacts"]} contacts, {s["opt"]} opted-in. Permission-based follow-up करा.'
        ))

    if not s["messages"]:
        advice.append((
            "warning",
            "Engagement",
            "Customer enquiries साठी योग्य follow-up नोंदवा."
        ))

    if not s["campaigns"]:
        advice.append((
            "warning",
            "Campaign Planning",
            "एक छोटा consent-based campaign plan करा."
        ))

    if s["pending"]:
        advice.append((
            "warning",
            "Payment Collection",
            f'₹{s["pending"]:,.2f} pending; due dates तपासा.'
        ))

    if s["lost"]:
        advice.append((
            "warning",
            "Lost Leads",
            f'{s["lost"]} lost leads ची कारणे तपासा.'
        ))

    advicehtml = "".join(
        f'<div class="insight {t}"><h3>{h(a)}</h3><p>{h(b)}</p></div>'
        for t, a, b in advice
    )

    return layout(f"""
    <h2>AI Business Growth Advisor</h2>

    <div class=card>
        <form>
            <label>Business</label>
            <select name=business_id>{business_options(bid)}</select>
            <button>Analyze</button>
        </form>
    </div>

    <div class=grid>
        {''.join(
            f'<div class=card><div class=metric>{v}</div>{lab}</div>'
            for v, lab in [
                (score, 'Readiness Score'),
                (s['contacts'], 'Contacts'),
                (s['opt'], 'Opt-ins'),
                (s['messages'], 'Messages'),
                (s['campaigns'], 'Campaigns'),
                (f'₹{s["revenue"]:,.2f}', 'Revenue'),
                (f'₹{s["pending"]:,.2f}', 'Pending'),
                (f'₹{s["expenses"]:,.2f}', 'Expenses'),
                (s['lost'], 'Lost Leads')
            ]
        )}
    </div>

    <div class=card>
        <h3>Growth Insights</h3>
        {advicehtml}
    </div>

    <div class=card>
        <h3>30-Day Action Plan</h3>
        <ol>
            <li>Week 1: Add qualified CRM leads and record consent accurately.</li>
            <li>Week 2: Complete due follow-ups and schedule next actions.</li>
            <li>Week 3: Run a consent-based campaign and measure replies.</li>
            <li>Week 4: Review revenue, expenses and lost leads.</li>
        </ol>
    </div>

    <p class=alert>
        Heuristic score, not AI prediction or guaranteed profit.
    </p>
    """)


@app.route("/sales-pipeline", methods=["GET", "POST"])
def sales_pipeline():
    c = db()

    bs = c.execute(
        "SELECT id,name FROM businesses ORDER BY name"
    ).fetchall()

    bid = (
        request.values.get("business_id", type=int)
        or (bs[0]["id"] if bs else None)
    )

    stages = [
        "Lead", "Enquiry", "Proposal",
        "Negotiation", "Won", "Lost"
    ]

    if request.method == "POST":
        try:
            if request.form.get("action") == "update":
                c.execute("""
                    UPDATE sales_leads
                    SET stage=?,probability=?,lost_reason=?,
                        next_action=?,due_date=?,updated_at=?
                    WHERE id=? AND business_id=?
                """, (
                    esc(request.form.get("stage")),
                    int(request.form.get("probability") or 10),
                    esc(request.form.get("lost_reason")),
                    esc(request.form.get("next_action")),
                    esc(request.form.get("due_date")),
                    now(),
                    int(request.form["lead_id"]),
                    bid
                ))

            else:
                c.execute("""
                    INSERT INTO sales_leads(
                        business_id,contact_id,lead_title,stage,
                        expected_value,probability,source,next_action,
                        due_date,notes,created_at,updated_at
                    )
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                """, (
                    bid,
                    request.form.get("contact_id") or None,
                    esc(request.form.get("lead_title")),
                    esc(request.form.get("stage")) or "Lead",
                    float(request.form.get("expected_value") or 0),
                    int(request.form.get("probability") or 10),
                    esc(request.form.get("source")) or "Manual",
                    esc(request.form.get("next_action")),
                    esc(request.form.get("due_date")),
                    esc(request.form.get("notes")),
                    now(),
                    now()
                ))

            c.commit()
            flash("Sales lead saved/updated.")
            c.close()

            return redirect(url_for(
                "sales_pipeline",
                business_id=bid
            ))

        except (ValueError, sqlite3.Error) as e:
            c.rollback()
            flash("Pipeline error: " + str(e))

    contacts = c.execute("""
        SELECT id,name,phone FROM contacts
        WHERE business_id=? ORDER BY name
    """, (bid,)).fetchall() if bid else []

    leads = c.execute("""
        SELECT l.*,co.name customer
        FROM sales_leads l
        LEFT JOIN contacts co ON co.id=l.contact_id
        WHERE l.business_id=?
        ORDER BY l.updated_at DESC
    """, (bid,)).fetchall() if bid else []

    c.close()

    openval = sum(
        x["expected_value"]
        for x in leads
        if x["stage"] not in ("Lost", "Won")
    )

    won = sum(
        x["expected_value"]
        for x in leads
        if x["stage"] == "Won"
    )

    contopts = '<option value="">Unlinked</option>' + "".join(
        f'<option value="{x["id"]}">'
        f'{h(x["name"])} ({h(x["phone"])})</option>'
        for x in contacts
    )

    rowhtml = "".join(
        f"""
        <tr>
            <td>
                {h(x["lead_title"])}<br>
                {h(x["customer"] or "Unlinked")}
            </td>

            <td>₹{x["expected_value"]:,.2f}</td>

            <td>
                <form method=post>
                    <input type=hidden name=action value=update>
                    <input type=hidden name=business_id value="{bid}">
                    <input type=hidden name=lead_id value="{x["id"]}">

                    <select name=stage>
                        {''.join(
                            f'<option {"selected" if x["stage"]==st else ""}>{st}</option>'
                            for st in stages
                        )}
                    </select>

                    <label>Probability</label>
                    <input type=number min=0 max=100
                        name=probability value="{x["probability"]}">

                    <label>Lost reason</label>
                    <input name=lost_reason value="{h(x["lost_reason"])}">

                    <label>Next action</label>
                    <input name=next_action value="{h(x["next_action"])}">

                    <label>Due</label>
                    <input type=date name=due_date value="{h(x["due_date"])}">

                    <button>Update</button>
                </form>
            </td>
        </tr>
        """
        for x in leads
    )

    return layout(f"""
    <h2>Sales Pipeline</h2>

    <div class=card>
        <form>
            <label>Business</label>
            <select name=business_id>{business_options(bid)}</select>
            <button>View</button>
        </form>

        <p>
            Total Leads: {len(leads)}
            | Open Value: ₹{openval:,.2f}
            | Won: ₹{won:,.2f}
        </p>
    </div>

    <div class=card>
        <h3>Add Opportunity</h3>

        <form method=post>
            <input type=hidden name=business_id value="{bid}">

            <label>Lead title</label>
            <input name=lead_title required>

            <label>Contact</label>
            <select name=contact_id>{contopts}</select>

            <label>Stage</label>
            <select name=stage>
                {''.join(f'<option>{st}</option>' for st in stages)}
            </select>

            <label>Expected Value ₹</label>
            <input type=number min=0 step=.01
                name=expected_value value=0>

            <label>Probability %</label>
            <input type=number min=0 max=100
                name=probability value=10>

            <label>Source</label>
            <input name=source value=Manual>

            <label>Next Action</label>
            <input name=next_action>

            <label>Due</label>
            <input type=date name=due_date>

            <label>Notes</label>
            <textarea name=notes></textarea>

            <button>Save Lead</button>
        </form>
    </div>

    <div class=card>
        <h3>Pipeline Records</h3>

        <table>
            <tr>
                <th>Lead</th>
                <th>Value</th>
                <th>Update Stage / Details</th>
            </tr>

            {rowhtml or '<tr><td colspan=3>No leads yet.</td></tr>'}
        </table>
    </div>
    """)


@app.route("/whatsapp-live", methods=["GET", "POST"])
def whatsapp_live():
    c = db()

    bs = c.execute(
        "SELECT id,name FROM businesses ORDER BY name"
    ).fetchall()

    bid = (
        request.values.get("business_id", type=int)
        or (bs[0]["id"] if bs else None)
    )

    cfg = c.execute(
        "SELECT * FROM wa_api_config WHERE business_id=?",
        (bid,)
    ).fetchone() if bid else None

    if request.method == "POST":
        action = request.form.get("action")

        if action == "save":
            api_version = (
                esc(request.form.get("api_version")) or "v25.0"
            )

            c.execute("""
                INSERT INTO wa_api_config(
                    business_id,phone_number_id,waba_id,
                    access_token,api_version,
                    webhook_verify_token,updated_at
                )
                VALUES(?,?,?,?,?,?,?)

                ON CONFLICT(business_id) DO UPDATE SET
                    phone_number_id=excluded.phone_number_id,
                    waba_id=excluded.waba_id,
                    access_token=excluded.access_token,
                    api_version=excluded.api_version,
                    webhook_verify_token=excluded.webhook_verify_token,
                    updated_at=excluded.updated_at
            """, (
                bid,
                esc(request.form.get("phone_number_id")),
                esc(request.form.get("waba_id")),
                esc(request.form.get("access_token")),
                api_version,
                esc(request.form.get("verify_token")),
                now()
            ))

            c.commit()
            c.close()

            flash("API settings saved locally. Protect DB/token.")

            return redirect(url_for(
                "whatsapp_live",
                business_id=bid
            ))

        if action == "send":
            cid = int(request.form.get("contact_id") or 0)

            contact = c.execute("""
                SELECT * FROM contacts
                WHERE id=? AND business_id=?
            """, (cid, bid)).fetchone()

            cfg = c.execute("""
                SELECT * FROM wa_api_config
                WHERE business_id=?
            """, (bid,)).fetchone()

            body = esc(request.form.get("body"))

            if not contact or not contact["opt_in"]:
                flash("Blocked: contact not found or opt-in not recorded.")

            elif not cfg or not cfg["phone_number_id"] or not cfg["access_token"]:
                flash("Configure Cloud API first.")

            elif not body:
                flash("Message body required.")

            else:
                try:
                    import requests

                    recipient = normalize_whatsapp_number(
                        contact["phone"]
                    )

                    api_version = (
                        esc(cfg["api_version"]) or "v25.0"
                    )

                    endpoint = (
                        f"https://graph.facebook.com/"
                        f"{api_version}/"
                        f"{cfg['phone_number_id']}/messages"
                    )

                    payload = {
                        "messaging_product": "whatsapp",
                        "recipient_type": "individual",
                        "to": recipient,
                        "type": "text",
                        "text": {
                            "preview_url": False,
                            "body": body
                        }
                    }

                    resp = requests.post(
                        endpoint,
                        json=payload,
                        headers={
                            "Authorization":
                            "Bearer " + cfg["access_token"]
                        },
                        timeout=20
                    )

                    status = "Accepted" if resp.ok else "Failed"

                    c.execute("""
                        INSERT INTO messages(
                            business_id,contact_id,kind,body,status,created_at
                        )
                        VALUES(?,?,?,?,?,?)
                    """, (
                        bid, cid, "WhatsApp Cloud API",
                        body, status, now()
                    ))

                    c.commit()

                    flash(
                        f"Sent to: +{recipient} | API status "
                        f"{resp.status_code}: "
                        + (
                            "request accepted by Meta."
                            if resp.ok else resp.text[:250]
                        )
                    )

                except ValueError as e:
                    flash("Phone number error: " + str(e))

                except Exception as e:
                    flash("API error: " + str(e)[:200])

            c.close()

            return redirect(url_for(
                "whatsapp_live",
                business_id=bid
            ))

    contacts = c.execute("""
        SELECT id,name,phone,opt_in FROM contacts
        WHERE business_id=? ORDER BY name
    """, (bid,)).fetchall() if bid else []

    c.close()

    return layout(f"""
    <h2>WhatsApp Cloud API Live</h2>

    <p>
        Real sending needs Meta setup, approved sender,
        permissions and customer opt-in.
        Test only with your own opted-in number.
    </p>

    <div class=card>
        <form>
            <label>Business</label>
            <select name=business_id>{business_options(bid)}</select>
            <button>Choose</button>
        </form>
    </div>

    <div class=card>
        <h3>Credentials</h3>

        <form method=post>
            <input type=hidden name=business_id value="{bid}">
            <input type=hidden name=action value=save>

            <label>Phone Number ID</label>
            <input name=phone_number_id
                value="{h(cfg['phone_number_id'] if cfg else '')}" required>

            <label>WABA ID</label>
            <input name=waba_id
                value="{h(cfg['waba_id'] if cfg else '')}">

            <label>Graph API Version</label>
            <input name=api_version
                value="{h(cfg['api_version'] if cfg else 'v25.0')}">

            <label>Access Token (stored in SQLite; protect this DB)</label>
            <input type=password name=access_token
                value="{h(cfg['access_token'] if cfg else '')}" required>

            <label>Webhook Verify Token</label>
            <input name=verify_token
                value="{h(cfg['webhook_verify_token'] if cfg else '')}">

            <button>Save Settings</button>
        </form>
    </div>

    <div class=card>
        <h3>Send Text Message</h3>

        <form method=post>
            <input type=hidden name=business_id value="{bid}">
            <input type=hidden name=action value=send>

            <label>Opt-in contact</label>
            <select name=contact_id>
                {''.join(
                    f'<option value="{x["id"]}">'
                    f'{h(x["name"])} • {h(x["phone"])} • '
                    f'{"Opt-in" if x["opt_in"] else "No opt-in"}'
                    f'</option>'
                    for x in contacts
                )}
            </select>

            <label>Message</label>
            <textarea name=body maxlength=4000 required></textarea>

            <button>Send via WhatsApp</button>
        </form>
    </div>

    <p class=alert>
        Production must use environment secrets, authenticated users,
        CSRF protection and secure webhook verification.
    </p>
    """)


@app.route("/business-chatbot", methods=["GET", "POST"])
def business_chatbot():
    c = db()

    bs = c.execute(
        "SELECT id,name FROM businesses ORDER BY name"
    ).fetchall()

    bid = (
        request.values.get("business_id", type=int)
        or (bs[0]["id"] if bs else None)
    )

    if request.method == "POST":
        c.execute("""
            INSERT INTO chatbot_knowledge(
                business_id,keyword,answer,language,active,created_at
            )
            VALUES(?,?,?,?,1,?)
        """, (
            bid,
            esc(request.form.get("keyword")).lower(),
            esc(request.form.get("answer")),
            esc(request.form.get("language")) or "Both",
            now()
        ))

        c.commit()
        c.close()

        flash("Chatbot rule saved.")

        return redirect(url_for(
            "business_chatbot",
            business_id=bid
        ))

    kb = c.execute("""
        SELECT * FROM chatbot_knowledge
        WHERE business_id=?
        ORDER BY id DESC
    """, (bid,)).fetchall() if bid else []

    c.close()

    q = esc(request.args.get("q")).lower()

    match = next(
        (
            x for x in kb
            if x["keyword"] and x["keyword"] in q
        ),
        None
    )

    return layout(f"""
    <h2>Business Keyword Chatbot</h2>

    <p>
        Rule-based FAQ preview.
        Incoming WhatsApp webhook automation is not connected.
    </p>

    <div class=card>
        <form>
            <label>Business</label>
            <select name=business_id>{business_options(bid)}</select>
            <button>View</button>
        </form>

        <h3>Add FAQ Rule</h3>

        <form method=post>
            <input type=hidden name=business_id value="{bid}">

            <label>Keyword</label>
            <input name=keyword required>

            <label>Reply</label>
            <textarea name=answer required></textarea>

            <label>Language</label>
            <select name=language>
                <option>Both</option>
                <option>Marathi</option>
                <option>English</option>
            </select>

            <button>Save Rule</button>
        </form>

        <h3>Preview</h3>

        <form>
            <input type=hidden name=business_id value="{bid}">
            <input name=q placeholder="Type a keyword">
            <button>Test Reply</button>
        </form>

        {
            f'<p><b>Answer:</b> {h(match["answer"])}</p>'
            if q and match
            else (
                '<p>No matching FAQ; route to human agent.</p>'
                if q else ''
            )
        }
    </div>

    <div class=card>
        <h3>Saved Rules</h3>
        {table(kb,['keyword','answer','language','active'])}
    </div>
    """)


@app.route("/reports-analytics")
def reports_analytics():
    c = db()

    bs = c.execute(
        "SELECT id,name FROM businesses ORDER BY name"
    ).fetchall()

    bid = (
        request.args.get("business_id", type=int)
        or (bs[0]["id"] if bs else None)
    )

    vals = {}

    if bid:
        vals["contacts"] = c.execute(
            "SELECT COUNT(*) FROM contacts WHERE business_id=?",
            (bid,)
        ).fetchone()[0]

        vals["optins"] = c.execute(
            "SELECT COALESCE(SUM(opt_in),0) FROM contacts WHERE business_id=?",
            (bid,)
        ).fetchone()[0]

        vals["messages"] = c.execute(
            "SELECT COUNT(*) FROM messages WHERE business_id=?",
            (bid,)
        ).fetchone()[0]

        vals["campaigns"] = c.execute(
            "SELECT COUNT(*) FROM campaigns WHERE business_id=?",
            (bid,)
        ).fetchone()[0]

        vals["revenue"] = c.execute("""
            SELECT COALESCE(SUM(amount),0)
            FROM revenue_entries
            WHERE business_id=?
            AND entry_type IN ('Revenue','Payment Received')
        """, (bid,)).fetchone()[0]

        vals["pending"] = c.execute("""
            SELECT COALESCE(SUM(amount),0)
            FROM revenue_entries
            WHERE business_id=?
            AND entry_type='Pending Payment'
            AND status NOT IN ('Paid','Closed')
        """, (bid,)).fetchone()[0]

        leads = c.execute("""
            SELECT stage,COUNT(*) n,
                   COALESCE(SUM(expected_value),0) val
            FROM sales_leads
            WHERE business_id=?
            GROUP BY stage
        """, (bid,)).fetchall()

    else:
        leads = []

    c.close()

    cards = "".join(
        f'<div class=card><div class=metric>{v}</div>{lab}</div>'
        for lab, v in vals.items()
    )

    return layout(f"""
    <h2>Reports & Analytics</h2>

    <div class=card>
        <form>
            <label>Business</label>
            <select name=business_id>{business_options(bid)}</select>
            <button>Refresh</button>
        </form>
    </div>

    <div class=grid>{cards}</div>

    <div class=card>
        <h3>Pipeline by Stage</h3>
        {table(leads,['stage','n','val'])}
    </div>

    <p>
        <a href=/export-messages>Export messages CSV</a>
        |
        <a href=/export-revenue?business_id={bid}>Export revenue CSV</a>
        |
        Browser Print → Save as PDF
    </p>
    """)


@app.route("/export-revenue")
def export_revenue():
    bid = request.args.get("business_id", type=int) or 1

    c = db()

    rows = c.execute("""
        SELECT * FROM revenue_entries
        WHERE business_id=?
        ORDER BY entry_date DESC
    """, (bid,)).fetchall()

    c.close()

    out = io.StringIO()
    w = csv.writer(out)

    w.writerow([
        "id", "business_id", "contact_id", "entry_type",
        "amount", "title", "due_date", "entry_date",
        "status", "notes", "created_at"
    ])

    w.writerows([list(r) for r in rows])

    return Response(
        out.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition":
            "attachment; filename=revenue_report.csv"
        }
    )


@app.route("/saas-accounts", methods=["GET", "POST"])
def saas_accounts():
    c = db()

    bs = c.execute(
        "SELECT id,name FROM businesses ORDER BY name"
    ).fetchall()

    if request.method == "POST":
        bid = int(request.form.get("business_id") or 0)
        name = esc(request.form.get("full_name"))
        email = esc(request.form.get("email")).lower()
        pw = request.form.get("password") or ""

        if len(pw) < 10:
            flash("Password must be at least 10 characters.")

        elif not c.execute(
            "SELECT id FROM businesses WHERE id=?",
            (bid,)
        ).fetchone():
            flash("Select a valid business.")

        else:
            try:
                c.execute("""
                    INSERT INTO saas_users(
                        business_id,full_name,email,password_hash,
                        role,active,created_at
                    )
                    VALUES(?,?,?,?,?,?,?)
                """, (
                    bid, name, email,
                    generate_password_hash(pw),
                    "Owner", 1, now()
                ))

                c.commit()

                flash(
                    "Owner account record created "
                    "(login/authentication not implemented)."
                )

            except sqlite3.IntegrityError:
                flash("Email already registered.")

        c.close()

        return redirect(url_for("saas_accounts"))

    users = c.execute("""
        SELECT u.id,u.full_name,u.email,u.role,u.active,
               b.name business
        FROM saas_users u
        JOIN businesses b ON b.id=u.business_id
        ORDER BY u.id DESC
    """).fetchall()

    c.close()

    return layout(f"""
    <h2>SaaS Accounts — Prototype</h2>

    <p class=alert>
        Creates account records only.
        No login, session authorization or tenant isolation yet.
        Do not expose publicly until production security is implemented.
    </p>

    <div class=card>
        <form method=post>
            <label>Business</label>
            <select name=business_id required>{business_options()}</select>

            <label>Owner Name</label>
            <input name=full_name required>

            <label>Email</label>
            <input type=email name=email required>

            <label>Password (10+ characters)</label>
            <input type=password name=password minlength=10 required>

            <button>Create Account</button>
        </form>
    </div>

    {table(users,['id','full_name','email','role','active','business'])}
    """)


@app.route("/health")
def health():
    return {
        "status": "ok",
        "app": "CyberBridge WA Suite V2 + AI Business Brain",
        "mode": "rule-based intelligence"
    }


@app.route("/webhook", methods=["GET", "POST"])
def webhook():
    # Placeholder only.
    # Meta verification/signature checks and event processing
    # are not implemented yet.

    if request.method == "GET":
        return (
            "Webhook placeholder. Configure Meta verification "
            "securely before production.",
            200
        )

    return {
        "received": True,
        "note": "Webhook placeholder; not connected to Meta event processing."
    }, 200


if __name__ == "__main__":
    # Safe to call again: tables already exist.
    init_db()

    print(
        "CyberBridge WA Suite V2 running at "
        "http://127.0.0.1:5000"
    )

    app.run(
        host="127.0.0.1",
        port=int(os.environ.get("PORT", "5000")),
        debug=False
    )
