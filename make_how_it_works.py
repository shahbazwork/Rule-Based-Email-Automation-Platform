"""
Generates 'How_It_Works.docx' — a professional documentation file
explaining the Email Automation System.
"""

from docx import Document
from docx.shared import Pt, RGBColor, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH

doc = Document()

# ---------- Set default font ----------
style = doc.styles["Normal"]
style.font.name = "Calibri"
style.font.size = Pt(11)


def add_heading(text, level=1, color=(0, 51, 102)):
    h = doc.add_heading(text, level=level)
    for run in h.runs:
        run.font.color.rgb = RGBColor(*color)


def add_para(text, bold=False, size=11):
    p = doc.add_paragraph()
    run = p.add_run(text)
    run.bold = bold
    run.font.size = Pt(size)


def add_bullet(text):
    doc.add_paragraph(text, style="List Bullet")


def add_numbered(text):
    doc.add_paragraph(text, style="List Number")


# =====================================================
# COVER
# =====================================================
title = doc.add_heading("Email Automation System", level=0)
title.alignment = WD_ALIGN_PARAGRAPH.CENTER

subtitle = doc.add_paragraph()
subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
sub_run = subtitle.add_run("How It Works — Technical Documentation")
sub_run.italic = True
sub_run.font.size = Pt(14)

doc.add_paragraph()
doc.add_paragraph()


# =====================================================
# OVERVIEW
# =====================================================
add_heading("1. Project Overview", level=1)
add_para(
    "This is a manual-trigger email automation system built with Python and Streamlit. "
    "It works like a simplified n8n workflow — a pipeline of 7 fixed nodes where data "
    "flows from one node to the next automatically. The user uploads recipient data via Excel, "
    "uploads email templates via Word documents, and clicks 'Run Daily Campaign' to send emails "
    "with automatic follow-up support."
)


# =====================================================
# TECH STACK
# =====================================================
add_heading("2. Tools & Technologies Used", level=1)
add_bullet("Python 3.13 — core programming language")
add_bullet("Streamlit — interactive web dashboard")
add_bullet("pandas + openpyxl — Excel file parsing")
add_bullet("python-docx — Word document parsing")
add_bullet("Jinja2 — template variable rendering")
add_bullet("SQLite (built-in) — database for records, templates, logs")
add_bullet("smtplib (built-in) — sending emails via SMTP_SSL")
add_bullet("python-dotenv — secure credential management")
add_bullet("Hostinger SMTP — email delivery service (port 465 SSL)")


# =====================================================
# ARCHITECTURE — 7 NODES
# =====================================================
add_heading("3. The 7 Pipeline Nodes", level=1)
add_para(
    "Each node has a single responsibility and is executed in strict order. "
    "Data flows from one node to the next, n8n-style."
)

add_heading("Node 1 — Excel Reader", level=2)
add_para(
    "Reads the uploaded .xlsx file, validates all 6 mandatory columns "
    "(person_name, business_name, email, template_number, followup_template_number, "
    "followup_days), checks email format with regex, and ensures all integer fields are valid. "
    "Raises clear, user-friendly errors instead of silently skipping bad rows."
)

add_heading("Node 2 — Template Loader", level=2)
add_para(
    "Reads the uploaded .docx file using a strict paragraph order: "
    "Paragraph 1 = Template Number, Paragraph 2 = Subject line, "
    "Paragraphs 3+ = body text joined with newlines. "
    "Returns a clean dict ready for storage."
)

add_heading("Node 3 — Database Store", level=2)
add_para(
    "Manages a SQLite database with 3 tables: records (recipients), templates (email content), "
    "and logs (every send attempt). The database file and folder are auto-created on first run. "
    "Templates use INSERT OR REPLACE so re-uploading a template with the same number updates it."
)

add_heading("Node 4 — Template Matcher", level=2)
add_para(
    "Takes a record + email_type ('new' or 'followup') and looks up the correct template "
    "from the database. For new emails, uses record's template_number. For follow-ups, "
    "uses followup_template_number. Returns a merged dictionary or a graceful error if "
    "the template is missing."
)

add_heading("Node 5 — Email Builder", level=2)
add_para(
    "Renders Jinja2 placeholders in the subject and body. Available variables are "
    "{{ person_name }}, {{ business_name }}, and {{ email }}. After rendering, no "
    "placeholders remain — output is the final email content."
)

add_heading("Node 6 — Email Sender", level=2)
add_para(
    "Connects to Hostinger SMTP via smtplib.SMTP_SSL on port 465. Loads credentials "
    "from .env (never hardcoded). On any exception (auth failure, network error, etc.), "
    "the pipeline does NOT crash — instead, the error is captured and passed to the Logger. "
    "A configurable delay (SEND_DELAY_SECONDS) is applied between sends to avoid rate limiting."
)

add_heading("Node 7 — Logger", level=2)
add_para(
    "Records every send attempt (success or failure) in two places: the SQLite logs table "
    "(for the Logs tab), and Python's logging module (for console output). "
    "Stores email, template number, email type ('new'/'followup'), status ('sent'/'failed'), "
    "error message (if any), and a UTC timestamp."
)


# =====================================================
# DAILY CAMPAIGN LOGIC
# =====================================================
add_heading("4. Daily Campaign Logic — 3 Cases", level=1)
add_para(
    "When the user clicks 'Run Daily Campaign', the pipeline iterates through every "
    "record and applies one of three cases:"
)

add_heading("CASE 1 — New record (never emailed)", level=2)
add_bullet("Send first email using record's template_number")
add_bullet("On success: set last_email_sent_at = current UTC datetime")
add_bullet("Log entry created with email_type = 'new'")

add_heading("CASE 2 — Follow-up due", level=2)
add_bullet("First email already sent, but followup_sent = 0")
add_bullet("Calculate due_date = last_email_sent_at + followup_days")
add_bullet("If today's date >= due_date: send follow-up using followup_template_number")
add_bullet("On success: set followup_sent = 1 (permanent lock)")
add_bullet("Log entry created with email_type = 'followup'")
add_bullet("If not yet due: skip the record (counted as 'skipped' in summary)")

add_heading("CASE 3 — Follow-up already sent", level=2)
add_bullet("followup_sent = 1, meaning the record is complete")
add_bullet("Skip silently — record is never touched again")


# =====================================================
# UI DASHBOARD
# =====================================================
add_heading("5. Streamlit Dashboard — 4 Tabs", level=1)

add_heading("Tab 1 — Upload Data", level=2)
add_para(
    "User uploads an Excel file containing recipient data. The system validates all rows, "
    "shows a preview table, and only saves to the database when the user clicks "
    "'Confirm and Save'."
)

add_heading("Tab 2 — Upload Templates", level=2)
add_para(
    "User uploads Word document templates one at a time. Each template's number, subject, "
    "and body are previewed. The user clicks 'Confirm and Save' to store it. Both "
    "first-email and follow-up templates use the same format."
)

add_heading("Tab 3 — Run Campaign", level=2)
add_para(
    "Two main actions: 'Preview Emails' (renders all emails without sending — safe testing), "
    "and 'Run Daily Campaign' (executes the 3-case logic and sends real emails). "
    "After completion, a summary panel shows 5 counters: New sent, Follow-ups sent, "
    "Failed, Skipped, Total. Failed records are displayed with their error messages."
)

add_heading("Tab 4 — Logs", level=2)
add_para(
    "Displays every send attempt in a filterable table. Filters available: Status (All/Sent/Failed) "
    "and Email Type (All/New/Follow-up). A 'Retry Failed' button re-runs the pipeline for all "
    "failed entries — useful for transient SMTP errors."
)


# =====================================================
# DAILY WORKFLOW
# =====================================================
add_heading("6. Daily Workflow (User Steps)", level=1)
add_numbered("Open the dashboard: streamlit run app.py")
add_numbered("Tab 1: Upload Excel with new recipient data (one-time per campaign)")
add_numbered("Tab 2: Upload Word templates for first email and follow-up (one-time)")
add_numbered("Tab 3: Click 'Run Daily Campaign' once per day")
add_numbered("Tab 4: Review logs, retry failed emails if any")


# =====================================================
# SECURITY
# =====================================================
add_heading("7. Security Practices", level=1)
add_bullet("All SMTP credentials stored in .env — never hardcoded in Python files")
add_bullet(".env file is gitignored — credentials never committed to version control")
add_bullet("database/ folder is gitignored — production data stays local")
add_bullet("Email format validated with regex before send attempts")
add_bullet("Followup_sent flag prevents duplicate follow-ups (permanent lock)")
add_bullet("All exceptions caught and logged — pipeline never crashes mid-run")


# =====================================================
# PROJECT FILES
# =====================================================
add_heading("8. Project Structure", level=1)
add_para("Final folder layout:", bold=True)
doc.add_paragraph(
    "email_automation/\n"
    "├── app.py                       (Streamlit entry point)\n"
    "├── pipeline.py                  (Daily campaign orchestrator)\n"
    "├── nodes/\n"
    "│   ├── excel_reader.py         (Node 1)\n"
    "│   ├── template_loader.py      (Node 2)\n"
    "│   ├── db_store.py             (Node 3)\n"
    "│   ├── matcher.py              (Node 4)\n"
    "│   ├── email_builder.py        (Node 5)\n"
    "│   ├── email_sender.py         (Node 6)\n"
    "│   └── logger_node.py          (Node 7)\n"
    "├── uploads/                    (Sample + uploaded Excel files)\n"
    "├── templates_uploads/          (Sample + uploaded Word templates)\n"
    "├── database/                   (SQLite database — auto-created)\n"
    "├── .env                        (SMTP credentials — gitignored)\n"
    "├── .env.example                (Template for credentials)\n"
    "├── .gitignore\n"
    "├── requirements.txt\n"
    "└── README.md"
)


# =====================================================
# FOOTER
# =====================================================
doc.add_paragraph()
doc.add_paragraph()
footer = doc.add_paragraph()
footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
footer_run = footer.add_run("— End of Document —")
footer_run.italic = True
footer_run.font.color.rgb = RGBColor(120, 120, 120)


# ---------- Save ----------
doc.save("How_It_Works.docx")
print("✅ Created: How_It_Works.docx")