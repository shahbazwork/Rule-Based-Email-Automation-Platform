"""
NODE 6: Email Sender
--------------------
Sends emails via Hostinger SMTP using SSL on port 465.
Loads credentials from .env file (never hardcoded).

On any exception → does NOT crash the pipeline.
Returns an error message string for the Logger to record.
"""

import os
import time
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from dotenv import load_dotenv

# Load .env file once at module import
load_dotenv()


def send_email(to_email, subject, body):
    """
    Send a single email via Hostinger SMTP.

    Args:
        to_email (str):  recipient email address
        subject  (str):  rendered final subject
        body     (str):  rendered final body (plain text)

    Returns:
        dict: {
            "success": True,
            "error":   None
        }
        OR
        dict: {
            "success": False,
            "error":   "<error message>"
        }
    """

    # ---------- 1. Read credentials from .env ----------
    smtp_host     = os.getenv("SMTP_HOST")
    smtp_port     = os.getenv("SMTP_PORT")
    smtp_user     = os.getenv("SMTP_USER")
    smtp_password = os.getenv("SMTP_PASSWORD")
    sender_email  = os.getenv("SENDER_EMAIL")
    send_delay    = os.getenv("SEND_DELAY_SECONDS", "1")

    # ---------- 2. Validate config ----------
    if not all([smtp_host, smtp_port, smtp_user, smtp_password, sender_email]):
        return {
            "success": False,
            "error": "❌ Missing SMTP credentials in .env file"
        }

    try:
        smtp_port  = int(smtp_port)
        send_delay = float(send_delay)
    except ValueError:
        return {
            "success": False,
            "error": "❌ SMTP_PORT or SEND_DELAY_SECONDS in .env is not a number"
        }

    # ---------- 3. Build the email message ----------
    try:
        msg = MIMEMultipart()
        msg["From"]    = sender_email
        msg["To"]      = to_email
        msg["Subject"] = subject

        # Attach body as plain text (UTF-8 to support emojis / em-dashes)
        msg.attach(MIMEText(body, "plain", "utf-8"))
    except Exception as e:
        return {
            "success": False,
            "error": f"❌ Failed to build email message: {e}"
        }

    # ---------- 4. Send via SMTP_SSL (port 465) ----------
    try:
        # Port 465 uses SSL from the start — do NOT use SMTP() + starttls()
        with smtplib.SMTP_SSL(smtp_host, smtp_port) as server:
            server.login(smtp_user, smtp_password)
            server.sendmail(sender_email, to_email, msg.as_string())

        print(f"[EmailSender] ✅ Sent to {to_email}")

    except smtplib.SMTPAuthenticationError:
        return {
            "success": False,
            "error": "❌ SMTP authentication failed — check SMTP_USER / SMTP_PASSWORD in .env"
        }
    except smtplib.SMTPException as e:
        return {
            "success": False,
            "error": f"❌ SMTP error: {e}"
        }
    except Exception as e:
        return {
            "success": False,
            "error": f"❌ Unexpected error: {e}"
        }

    # ---------- 5. Wait SEND_DELAY_SECONDS to avoid SMTP rate limits ----------
    time.sleep(send_delay)

    return {
        "success": True,
        "error":   None
    }