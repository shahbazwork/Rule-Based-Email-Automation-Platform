"""
NODE 7: Logger
--------------
Records every send attempt to:
  1. SQLite `logs` table (for the Logs tab)
  2. Python's logging module (console)

v2 — accepts an optional `followup_step` so the Logs tab can show
which follow-up iteration (1..15) was attempted.
"""

import logging
from nodes.db_store import insert_log

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("EmailAutomation")


def log_email_attempt(email, template_number, email_type, status,
                      error_message=None, followup_step=0):
    """
    Args:
        email (str)
        template_number (int)
        email_type (str):     'new' | 'followup'
        status (str):         'sent' | 'failed'
        error_message (str|None)
        followup_step (int):  0 for new emails; 1..N for follow-ups
    """
    if status not in ("sent", "failed"):
        logger.error(f"Invalid status '{status}'")
        return False

    if email_type not in ("new", "followup"):
        logger.error(f"Invalid email_type '{email_type}'")
        return False

    try:
        insert_log(
            email=email,
            template_number=template_number,
            email_type=email_type,
            status=status,
            error_message=error_message,
            followup_step=followup_step,
        )
    except Exception as e:
        logger.error(f"Failed to write log to DB for {email}: {e}")
        return False

    step_text = f" step={followup_step}" if email_type == "followup" else ""
    if status == "sent":
        logger.info(
            f"✅ SENT     | {email:30} | template #{template_number}{step_text} | type: {email_type}"
        )
    else:
        logger.error(
            f"❌ FAILED   | {email:30} | template #{template_number}{step_text} | "
            f"type: {email_type} | error: {error_message}"
        )

    return True
