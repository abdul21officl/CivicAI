# CivicAI – AI Powered Smart Citizen & Governance Platform

A Final Year BCA project built entirely in **Python**, using **CustomTkinter** for a modern
desktop GUI, **SQLite** for storage, **OpenCV/Pillow** for AI-assisted image analysis, and
**scikit-learn** for lightweight, explainable text-classification "AI" features.

No web frameworks (Django/Flask/FastAPI), no JS frameworks (React/Node.js) are used anywhere.

---

## 1. Features Implemented

| Module | Status |
|---|---|
| Splash Screen | ✅ Implemented |
| Home Screen | ✅ Implemented |
| Login (Citizen / Officer / Admin) | ✅ Implemented, role-based |
| Registration (with all required fields) | ✅ Implemented |
| Unique User ID generation | ✅ Implemented |
| SQLite storage + encrypted (hashed+salted) passwords | ✅ Implemented |
| Email confirmation (SMTP) | ✅ Implemented (simulated by default, see below) |
| WhatsApp notifications | 🔶 Future Scope (stub function only) |
| Citizen Dashboard | ✅ Implemented |
| Complaint filing (image/video/pdf/document/voice/text) | ✅ Implemented |
| Live location tagging | 🔶 Future Scope (button present, shows notice) |
| AI complaint category detection | ✅ Implemented (TF-IDF/cosine similarity) |
| AI title & summary generation | ✅ Implemented |
| AI severity & priority assignment | ✅ Implemented |
| AI department recommendation | ✅ Implemented |
| AI image analysis (road damage, garbage, etc.) | ✅ Implemented (OpenCV heuristics) |
| YOLO / TensorFlow based detection | 🔶 Future Scope (stub function, see `ai/image_analysis.py`) |
| Complaint tracking (Received→Verified→Assigned→In Progress→Completed) | ✅ Implemented |
| Officer Dashboard (accept/reject/status/before-after photos/close) | ✅ Implemented |
| AI before/after work verification | ✅ Implemented (OpenCV diff heuristic) |
| Fake complaint advisory detection (never auto-rejects) | ✅ Implemented |
| Citizen Suggestions + AI duplicate merging | ✅ Implemented |
| Government Schemes (with AI-style eligibility/benefits/docs) | ✅ Implemented |
| Disaster Alerts | ✅ Implemented |
| Government Events | ✅ Implemented |
| Emergency Numbers | ✅ Implemented |
| Nearby Government Offices / Hospitals | ✅ Implemented (static sample data) |
| AI Chatbot (schemes, certificates, complaint status, offices) | ✅ Implemented |
| Admin Dashboard (users, officers, departments, schemes, alerts, events) | ✅ Implemented |
| Analytics (totals, pending, completed, department performance) | ✅ Implemented |
| Role-based access + hashed passwords | ✅ Implemented |

---

## 2. Folder Structure

```
CivicAI/
├── main.py                    # App entry point / screen controller
├── config.py                  # Central configuration & constants
├── requirements.txt
├── database/
│   └── db_manager.py          # SQLite schema + singleton DB manager
├── models/                    # OOP data-access layer
│   ├── user.py
│   ├── officer.py
│   ├── complaint.py
│   └── suggestion.py
├── ai/                        # "AI" modules (explainable ML/CV, not black-box)
│   ├── complaint_classifier.py
│   ├── severity_priority.py
│   ├── image_analysis.py
│   ├── fake_complaint_detector.py
│   ├── suggestion_merger.py
│   └── chatbot.py
├── gui/                       # CustomTkinter screens
│   ├── styles.py
│   ├── splash_screen.py
│   ├── home_screen.py
│   ├── login_screen.py
│   ├── registration_screen.py
│   ├── citizen_dashboard.py
│   ├── officer_dashboard.py
│   └── admin_dashboard.py
├── utils/
│   ├── security.py             # password hashing (SHA-256 + salt + pepper)
│   ├── id_generator.py
│   ├── email_service.py        # SMTP + WhatsApp stub
│   └── validators.py
├── data/
│   └── seed_data.py            # sample schemes/offices/hospitals/events
└── uploads/                    # citizen-submitted files land here
```

---

## 3. Setup & Run

```bash
# 1. Create & activate a virtual environment (recommended)
python -m venv venv
venv\Scripts\activate        # Windows
source venv/bin/activate     # macOS/Linux

# 2. Install dependencies
pip install -r requirements.txt

# 3. Run the application
python main.py
```

On first launch the app automatically creates `database/civicai.db`, the required
tables, a default **Admin** account, and seeds sample Schemes/Alerts/Events.

**Default Admin login:** User ID `ADMIN001` / Password `admin123`
(Change this immediately in a real deployment — see `database/db_manager.py::_seed_admin`.)

An Officer account must be created by the Admin from the **Manage Officers** tab
before an Officer can log in.

---

## 4. Email (SMTP) Configuration

By default `config.SMTP_ENABLED = False`, so confirmation/status emails are
**simulated** (printed to console + logged in the `notifications_log` table) —
this lets the whole app run and be demoed with zero external setup.

To send real emails:
1. Open `config.py`.
2. Set `SMTP_SENDER_EMAIL` / `SMTP_SENDER_PASSWORD` (use a Gmail **App Password**,
   not your normal password).
3. Set `SMTP_ENABLED = True`.

---

## 5. Future Scope (by design, not implemented)

- **WhatsApp Notifications** – `utils/email_service.py::send_whatsapp_notification()`
  is a stub. A real implementation would use the Twilio WhatsApp API or `pywhatkit`.
- **YOLO / TensorFlow based image detection** – `ai/image_analysis.py::analyze_image_with_yolo()`
  is a stub. The current build uses transparent OpenCV heuristics (edge density,
  HSV color ratios) instead of a trained deep-learning model, so the project has
  zero GPU/heavy-dependency requirements while still demonstrating a working,
  extensible AI image-analysis pipeline.
- **Live GPS location tagging** – UI button present in the citizen dashboard,
  currently shows a "future scope" notice instead of capturing real coordinates.

---

## 6. Design Notes for Viva / Presentation

- **Why not a black-box deep learning model for text/category classification?**
  A TF-IDF + cosine-similarity approach (`ai/complaint_classifier.py`) was chosen
  so that every AI decision is explainable and can be justified during evaluation,
  while still being genuinely data-driven (via scikit-learn) rather than simple
  if/else keyword matching alone.
- **Why does the AI never auto-reject complaints?** As required, `ai/fake_complaint_detector.py`
  only ever returns an advisory label (Genuine / Needs Verification / Suspicious).
  The Officer Dashboard always requires a human Accept/Reject action.
- **Security**: Passwords are never stored in plaintext — `utils/security.py` uses
  SHA-256 with a per-user random salt plus an application-wide pepper. Role-based
  access is enforced both at the login screen (role selector) and in each model's
  authenticate() method.
