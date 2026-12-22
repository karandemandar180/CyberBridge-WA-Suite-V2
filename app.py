from flask import Flask, request, redirect, url_for, render_template_string, flash
import sqlite3, os, csv, io, datetime, json

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(APP_DIR, "wa_suite_v2.db")
app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-local-demo-key")
BUSINESS_TYPES = ["General Business","LegalTech / Advocates","Cybersecurity / IT","Real Estate","Education / Coaching","Clinic / Healthcare","Retail / E-commerce","Manufacturing","Hotel / Travel","Dairy / Agriculture","Freelancer / Consultant","Other"]

def db():
    c=sqlite3.connect(DB_PATH)
    c.row_factory=sqlite3.Row
    return c

def init_db():
    c=db()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS businesses(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,type TEXT NOT NULL,phone TEXT DEFAULT '',email TEXT DEFAULT '',intro TEXT DEFAULT '',price_info TEXT DEFAULT '',created_at TEXT);
    CREATE TABLE IF NOT EXISTS contacts(id INTEGER PRIMARY KEY AUTOINCREMENT,business_id INTEGER NOT NULL,name TEXT NOT NULL,phone TEXT NOT NULL,email TEXT DEFAULT '',source TEXT DEFAULT 'Manual',tags TEXT DEFAULT '',opt_in INTEGER DEFAULT 0,created_at TEXT,UNIQUE(business_id,phone));
    CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY AUTOINCREMENT,business_id INTEGER,contact_id INTEGER,kind TEXT,body TEXT,status TEXT,created_at TEXT);
    CREATE TABLE IF NOT EXISTS campaigns(id INTEGER PRIMARY KEY AUTOINCREMENT,business_id INTEGER,title TEXT,body TEXT,created_at TEXT,status TEXT);
    CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT);
    """)
    if not c.execute("SELECT id FROM businesses LIMIT 1").fetchone():
        c.execute("INSERT INTO businesses(name,type,intro,price_info,created_at) VALUES(?,?,?,?,?)",
                  ("CyberBridge Digital Solutions","Cybersecurity / IT","Welcome to our business. How can we help you?","Please contact us for the latest pricing.",now()))
    c.commit(); c.close()

def now(): return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
def esc(s): return (s or "").strip()
def layout(content):
    return render_template_string("""<!doctype html><html><head><meta charset=utf-8><meta name=viewport content='width=device-width, initial-scale=1'><title>CyberBridge WA Suite V2</title>
    <style>body{font-family:Arial,sans-serif;background:#f2f5f9;margin:0;color:#172033}header{background:#132a46;color:white;padding:18px 24px}nav{background:#fff;padding:12px 24px;border-bottom:1px solid #ddd}nav a{margin-right:15px;color:#135ca8;text-decoration:none;font-weight:bold}.wrap{max-width:1100px;margin:22px auto;padding:0 15px}.card{background:white;padding:18px;margin:12px 0;border-radius:10px;box-shadow:0 1px 5px #ddd}input,select,textarea{padding:10px;width:100%;box-sizing:border-box;margin:5px 0 12px;border:1px solid #bbb;border-radius:5px}textarea{min-height:90px}button,.btn{background:#1769aa;color:white;padding:10px 15px;border:0;border-radius:5px;cursor:pointer}table{border-collapse:collapse;width:100%;background:white}td,th{border-bottom:1px solid #ddd;padding:9px;text-align:left}small,.muted{color:#667085}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}.alert{padding:10px;background:#fff2cc;border-radius:6px}</style></head><body><header><h2>CyberBridge WA Suite V2</h2><div>Universal WhatsApp Business Automation • Marathi + English</div></header>
    <nav><a href="/">Dashboard</a><a href="/businesses">Businesses</a><a href="/contacts">Contacts / CRM</a><a href="/messages">Message Log</a><a href="/campaigns">Campaigns</a><a href="/templates">Auto Reply Templates</a><a href="/import">Import CSV</a><a href="/setup">WhatsApp Setup</a></nav><div class=wrap>{{content|safe}}</div></body></html>""",content=content)

@app.route("/")
def home():
    c=db()
    b=c.execute("SELECT COUNT(*) n FROM businesses").fetchone()["n"]
    contacts=c.execute("SELECT COUNT(*) n FROM contacts").fetchone()["n"]
    opt=c.execute("SELECT COUNT(*) n FROM contacts WHERE opt_in=1").fetchone()["n"]
    msgs=c.execute("SELECT COUNT(*) n FROM messages").fetchone()["n"]
    campaigns=c.execute("SELECT COUNT(*) n FROM campaigns").fetchone()["n"]
    recent=c.execute("SELECT * FROM messages ORDER BY id DESC LIMIT 8").fetchall()
    c.close()
    return layout(f"""<h2>Dashboard</h2><div class=grid><div class=card><h3>{b}</h3>Businesses</div><div class=card><h3>{contacts}</h3>Contacts</div><div class=card><h3>{opt}</h3>Opt-in contacts</div><div class=card><h3>{msgs}</h3>Message log entries</div><div class=card><h3>{campaigns}</h3>Campaigns</div></div>
    <div class=card><h3>Quick Start</h3><p>1. Create business profiles. 2. Add contacts and record consent. 3. Set Auto Reply templates. 4. Create a campaign for opted-in contacts.</p><p class=alert>Demo mode logs messages only. Real WhatsApp delivery requires Cloud API configuration and compliant templates/consent.</p></div>
    <div class=card><h3>Recent Message Log</h3>{table(recent,['created_at','kind','body','status'])}</div>""")

def table(rows,cols):
    if not rows:return "<p>No records yet.</p>"
    return "<table><tr>"+''.join("<th>"+x+"</th>" for x in cols)+"</tr>"+''.join("<tr>"+''.join("<td>"+str(r[x] or "")[:240]+"</td>" for x in cols)+"</tr>" for r in rows)+"</table>"

@app.route("/businesses",methods=["GET","POST"])
def businesses():
    c=db()
    if request.method=="POST":
        c.execute("INSERT INTO businesses(name,type,phone,email,intro,price_info,created_at) VALUES(?,?,?,?,?,?,?)",
        (esc(request.form.get("name")),esc(request.form.get("type")),esc(request.form.get("phone")),esc(request.form.get("email")),esc(request.form.get("intro")),esc(request.form.get("price_info")),now()))
        c.commit();flash("Business profile saved.")
    rows=c.execute("SELECT * FROM businesses ORDER BY id DESC").fetchall();c.close()
    opts=''.join(f'<option>{t}</option>' for t in BUSINESS_TYPES)
    return layout(f"""<h2>Business Profiles</h2><div class=card><form method=post><label>Business name</label><input name=name required><label>Business type</label><select name=type>{opts}</select><label>Phone</label><input name=phone><label>Email</label><input name=email><label>Welcome / Intro</label><textarea name=intro></textarea><label>Price / service information</label><textarea name=price_info></textarea><button>Save Business</button></form></div><div class=card>{table(rows,['id','name','type','phone','email'])}</div>""")

def business_options():
    c=db(); rows=c.execute("SELECT id,name FROM businesses").fetchall();c.close()
    return ''.join(f'<option value="{r["id"]}">{r["name"]}</option>' for r in rows)

@app.route("/contacts",methods=["GET","POST"])
def contacts():
    c=db()
    if request.method=="POST":
        try:
            c.execute("INSERT OR IGNORE INTO contacts(business_id,name,phone,email,source,tags,opt_in,created_at) VALUES(?,?,?,?,?,?,?,?)",
             (int(request.form["business_id"]),esc(request.form["name"]),esc(request.form["phone"]),esc(request.form["email"]),esc(request.form["source"]),esc(request.form["tags"]),1 if request.form.get("opt_in") else 0,now()))
            c.commit();flash("Contact saved (duplicate business + phone is ignored).")
        except Exception as e: flash("Please check required fields: "+str(e))
    rows=c.execute("SELECT contacts.*,businesses.name business FROM contacts LEFT JOIN businesses ON businesses.id=contacts.business_id ORDER BY contacts.id DESC").fetchall();c.close()
    return layout(f"""<h2>Contacts / CRM</h2><div class=card><form method=post><label>Business</label><select name=business_id>{business_options()}</select><label>Customer name</label><input name=name required><label>WhatsApp phone (country code recommended)</label><input name=phone required placeholder=919876543210><label>Email</label><input name=email><label>Source</label><select name=source><option>Manual</option><option>Website Enquiry</option><option>Phone Call</option><option>Walk-in</option><option>Referral</option><option>CSV Import</option></select><label>Tags</label><input name=tags placeholder='lead, price enquiry, customer'><label><input type=checkbox name=opt_in value=1 style='width:auto'> Customer has consented to WhatsApp messages (opt-in)</label><button>Save Contact</button></form></div><div class=card>{table(rows,['id','business','name','phone','email','source','tags','opt_in'])}</div>""")

@app.route("/templates",methods=["GET","POST"])
def templates():
    c=db()
    if request.method=="POST":
        k=esc(request.form.get("key")).lower()
        c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)",(f"template_{k}",esc(request.form.get("body"))));c.commit();flash("Template saved.")
    rows=c.execute("SELECT key,value FROM settings WHERE key LIKE 'template_%'").fetchall();c.close()
    return layout("""<h2>Auto Reply Templates</h2><div class=card><p>Keywords supported in demo: hello, enquiry, price, call, missedcall, festival, human, नमस्कार.</p><form method=post><label>Keyword / Trigger</label><input name=key required placeholder=price><label>Reply message</label><textarea name=body required placeholder='Add business name, service details, price or contact instructions'></textarea><button>Save Template</button></form></div>"""+table(rows,['key','value'])+"""<div class=card><h3>Test Auto Reply</h3><form method=post action=/test-reply><label>Incoming message</label><input name=text required><button>Test Reply</button></form></div>""")

@app.route("/test-reply",methods=["POST"])
def test_reply():
    text=esc(request.form.get("text")).lower()
    c=db();rows=c.execute("SELECT key,value FROM settings WHERE key LIKE 'template_%'").fetchall()
    reply=""
    for r in rows:
        keyword=r["key"].replace("template_","")
        if keyword and keyword in text: reply=r["value"];break
    if not reply:
        if any(x in text for x in ["price","किंमत","दर"]):
            b=c.execute("SELECT price_info FROM businesses ORDER BY id LIMIT 1").fetchone();reply=b["price_info"] if b else "Please contact us for pricing."
        elif any(x in text for x in ["hello","hi","नमस्कार","enquiry","inquiry"]):
            b=c.execute("SELECT intro FROM businesses ORDER BY id LIMIT 1").fetchone();reply=b["intro"] if b else "Thank you for your enquiry."
        else: reply="Thank you for contacting us. Our team will get back to you. Reply HUMAN to request an agent."
    c.execute("INSERT INTO messages(kind,body,status,created_at) VALUES(?,?,?,?)",("Auto Reply Test",reply,"DEMO LOGGED",now()));c.commit();c.close()
    return layout(f"<div class=card><h2>Auto Reply Test Result</h2><p><b>Incoming:</b> {text}</p><p><b>Suggested reply:</b></p><pre>{reply}</pre><p class=alert>Reply tested and logged only; not sent to WhatsApp.</p><a href=/templates>Back</a></div>")

@app.route("/campaigns",methods=["GET","POST"])
def campaigns():
    c=db()
    if request.method=="POST":
        bid=int(request.form["business_id"]);title=esc(request.form["title"]);body=esc(request.form["body"])
        contacts=c.execute("SELECT id,name,phone FROM contacts WHERE business_id=? AND opt_in=1",(bid,)).fetchall()
        c.execute("INSERT INTO campaigns(business_id,title,body,created_at,status) VALUES(?,?,?,?,?)",(bid,title,body,now(),f"Demo logged to {len(contacts)} opted-in contacts"))
        for p in contacts:
            c.execute("INSERT INTO messages(business_id,contact_id,kind,body,status,created_at) VALUES(?,?,?,?,?,?)",(bid,p["id"],title,body,"DEMO LOGGED (not sent)",now()))
        c.commit();flash(f"Campaign demo logged for {len(contacts)} opted-in contacts. No WhatsApp messages were sent.")
    rows=c.execute("SELECT campaigns.*,businesses.name business FROM campaigns LEFT JOIN businesses ON businesses.id=campaigns.business_id ORDER BY campaigns.id DESC").fetchall();c.close()
    return layout(f"""<h2>Campaigns / Bulk Messaging</h2><div class=card><form method=post><label>Business</label><select name=business_id>{business_options()}</select><label>Campaign name</label><input name=title required placeholder=Diwali_Wishes><label>Message (Marathi / English)</label><textarea name=body required></textarea><button>Run Demo Campaign</button></form><p class=alert>Demo mode only: campaign is recorded for opted-in contacts. Live bulk send requires WhatsApp Cloud API, approved templates where required, opt-in and unsubscribe controls.</p></div><div class=card>{table(rows,['id','business','title','body','created_at','status'])}</div>""")

@app.route("/messages")
def messages():
    c=db();rows=c.execute("SELECT messages.*,businesses.name business,contacts.name contact FROM messages LEFT JOIN businesses ON businesses.id=messages.business_id LEFT JOIN contacts ON contacts.id=messages.contact_id ORDER BY messages.id DESC").fetchall();c.close()
    return layout("<h2>Message Log</h2>"+table(rows,['id','business','contact','kind','body','status','created_at'])+"<p><a href=/export-messages>Export CSV</a></p>")

@app.route("/import",methods=["GET","POST"])
def import_csv():
    result=""
    if request.method=="POST":
        f=request.files.get("file")
        bid=int(request.form["business_id"])
        if f:
            try:
                stream=io.StringIO(f.stream.read().decode("utf-8-sig"));reader=csv.DictReader(stream);c=db();count=0
                for r in reader:
                    name=esc(r.get("name") or r.get("Name"));phone=esc(r.get("phone") or r.get("Phone"))
                    if name and phone:
                        opt=str(r.get("opt_in") or r.get("OptIn") or "").lower() in ["1","yes","true","y"]
                        c.execute("INSERT OR IGNORE INTO contacts(business_id,name,phone,email,source,tags,opt_in,created_at) VALUES(?,?,?,?,?,?,?,?)",(bid,name,phone,esc(r.get("email") or r.get("Email")),"CSV Import",esc(r.get("tags") or r.get("Tags")),int(opt),now()));count+=1
                c.commit();c.close();result=f"Imported/processed {count} rows. Consent is only accepted from explicit opt_in column."
            except Exception as e: result="CSV error: "+str(e)
    return layout(f"""<h2>Import Contacts CSV</h2><div class=card><p>CSV columns: name, phone, email, tags, opt_in. opt_in must contain yes/true/1 only where consent exists.</p><form method=post enctype=multipart/form-data><label>Business</label><select name=business_id>{business_options()}</select><label>CSV file</label><input type=file name=file accept=.csv required><button>Import</button></form><p>{result}</p><a href=/sample.csv>Download sample CSV</a></div>""")

@app.route("/sample.csv")
def sample():
    return "name,phone,email,tags,opt_in\\nSample Customer,919876543210,sample@example.com,lead,yes\\n",200,{"Content-Type":"text/csv","Content-Disposition":"attachment; filename=contacts_sample.csv"}

@app.route("/export-messages")
def export_messages():
    c=db();rows=c.execute("SELECT created_at,kind,body,status FROM messages ORDER BY id DESC").fetchall();c.close()
    out=io.StringIO();w=csv.writer(out);w.writerow(["created_at","kind","body","status"]);w.writerows([tuple(r) for r in rows])
    return out.getvalue(),200,{"Content-Type":"text/csv","Content-Disposition":"attachment; filename=message_log.csv"}

@app.route("/setup")
def setup():
    return layout("""<h2>WhatsApp Cloud API Setup</h2><div class=card><h3>Required for real sending</h3><ol><li>Meta Business portfolio and WhatsApp Business Platform / Cloud API access</li><li>WhatsApp Business phone number and Phone Number ID</li><li>Access token stored securely as an environment variable (never paste it into public code)</li><li>Public HTTPS webhook URL and verify token for inbound messages/call events supported by provider</li><li>Approved message templates for business-initiated messaging where required</li><li>Customer opt-in, opt-out / STOP handling and messaging policy compliance</li></ol><p>Current V2 is a local CRM, template and campaign demo. It does not connect to WhatsApp API or place/track phone calls yet.</p><p>Call/Missed-call automation needs a telephony/CRM integration and explicit event data; it cannot detect calls from a normal PC app by itself.</p></div><div class=card><h3>Run locally</h3><code>python -m pip install -r requirements.txt</code><br><code>python app.py</code><p>Then open http://127.0.0.1:5000</p></div>""")

@app.route("/health")
def health(): return {"status":"ok","app":"CyberBridge WA Suite V2","mode":"demo"}

@app.route("/webhook",methods=["GET","POST"])
def webhook():
    # Placeholder endpoint; live webhook verification and signature validation must be implemented before public deployment.
    if request.method=="GET": return "Webhook endpoint placeholder. Configure secure verification before production.",200
    return {"received":True,"note":"Webhook placeholder; not connected to Meta Cloud API."},200

if __name__=="__main__":
    init_db()
    print("CyberBridge WA Suite V2 running at http://127.0.0.1:5000")
    app.run(host="127.0.0.1",port=5000,debug=False)
