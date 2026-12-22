CyberBridge WA Suite V2 - Universal All-Business Demo
====================================================
This is a separate V2 starter folder. It does NOT overwrite your existing V1 app.py or wa_suite.db.

Features:
- Multiple business profiles
- Business-separated contacts/CRM
- Explicit WhatsApp opt-in flag
- CSV contacts import
- Auto reply templates and local test reply
- Price / intro default reply suggestions
- Campaigns demo-logged to opted-in contacts
- Message log and CSV export
- Marathi / English message content support
- Setup guidance and health endpoint

IMPORTANT:
- Demo mode does not send actual WhatsApp messages.
- Real sending requires Meta WhatsApp Cloud API, credentials, public HTTPS webhook, approved templates where required, customer consent and policy compliance.
- Call / missed-call automation requires a supported telephony or CRM integration; this local app does not monitor calls.
- Before production: add login/authentication, CSRF protection, webhook signature/verification, secure secrets, audit/security review, opt-out handling and API integration.

Run:
1. Extract ZIP to a new folder, do not replace V1.
2. Double-click run_windows.bat (Windows with Python installed).
3. Open http://127.0.0.1:5000
4. Create business profiles, add contacts, set opt-in only when consent is obtained.
5. Try Templates > Test Auto Reply and Campaigns (demo logged).
