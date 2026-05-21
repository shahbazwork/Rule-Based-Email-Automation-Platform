"""
DAILY CAMPAIGN PIPELINE (v2)
----------------------------
Orchestrates the 7 nodes to send first emails AND recurring follow-ups.

Decision tree per record:

┌──────────────────────────────────────────────────────────────────────┐
│  STATUS check (paused/replied/completed)  →  SKIP                    │
│                                                                      │
│  CASE A — Never emailed (last_email_sent_at is NULL)                 │
│      → send first email (template_number)                            │
│      → stamp last_email_sent_at                                      │
│                                                                      │
│  CASE B — followups_sent_count >= max_followups                      │
│      → mark 'completed', SKIP                                        │
│                                                                      │
│  CASE C — Follow-up due                                              │
│      anchor = last_followup_sent_at or last_email_sent_at            │
│      if today >= anchor + followup_days:                             │
│          → send follow-up (followup_template_number)                 │
│          → increment followups_sent_count                            │
│          → stamp last_followup_sent_at                               │
│      else: SKIP (not due yet)                                        │
└──────────────────────────────────────────────────────────────────────┘
"""

from datetime import datetime, timedelta

from nodes.db_store import (
    get_all_records,
    update_last_email_sent,
    increment_followup_count,
    set_record_status,
)
from nodes.matcher import match_template
from nodes.email_builder import build_email
from nodes.email_sender import send_email
from nodes.logger_node import log_email_attempt


# ---------------------------------------------------------------------
# Status constants — keep in sync with db_store.set_record_status()
# ---------------------------------------------------------------------
STATUS_ACTIVE    = "active"
STATUS_PAUSED    = "paused"
STATUS_COMPLETED = "completed"
STATUS_REPLIED   = "replied"

NEW       = "new"
FOLLOWUP  = "followup"


# =====================================================================
# Helpers
# =====================================================================

def _parse_iso(iso_str):
    """Safely parse an ISO date string. Returns date or None."""
    if not iso_str:
        return None
    try:
        return datetime.fromisoformat(iso_str).date()
    except (ValueError, TypeError):
        return None


def _should_skip_for_status(record):
    """Returns a 'reason' string if the record should be skipped, else None."""
    status = record.get("sequence_status", STATUS_ACTIVE)
    if record.get("replied"):
        return "Recipient replied — sequence stopped"
    if status == STATUS_PAUSED:
        return "Sequence paused"
    if status == STATUS_REPLIED:
        return "Recipient replied — sequence stopped"
    if status == STATUS_COMPLETED:
        return "Sequence complete"
    return None


def _send_one(record, email_type, followup_step=0):
    """
    Run the full send sub-pipeline for one email: Matcher → Builder → Sender → Logger.

    Returns:
        {
          status: "sent" | "failed",
          error:  None or str,
          email:  str,
          template_number: int,
          followup_step:   int,
        }
    """
    email = record["email"]

    # 1. Match template
    match_result = match_template(record, email_type)
    if not match_result["success"]:
        log_email_attempt(
            email=email,
            template_number=0,
            email_type=email_type,
            status="failed",
            error_message=match_result["error"],
            followup_step=followup_step,
        )
        return {
            "status": "failed", "error": match_result["error"],
            "email": email, "template_number": 0,
            "followup_step": followup_step,
        }

    merged = match_result["data"]
    merged["followup_step"] = followup_step
    template_number = merged["template_number"]

    # 2. Build email (render Jinja2)
    try:
        built = build_email(merged)
    except Exception as e:
        msg = f"Render error: {e}"
        log_email_attempt(
            email=email, template_number=template_number,
            email_type=email_type, status="failed",
            error_message=msg, followup_step=followup_step,
        )
        return {
            "status": "failed", "error": msg, "email": email,
            "template_number": template_number, "followup_step": followup_step,
        }

    # 3. Send
    send_result = send_email(
        to_email=email,
        subject=built["final_subject"],
        body=built["final_body"],
    )

    if not send_result["success"]:
        log_email_attempt(
            email=email, template_number=template_number,
            email_type=email_type, status="failed",
            error_message=send_result["error"], followup_step=followup_step,
        )
        return {
            "status": "failed", "error": send_result["error"],
            "email": email, "template_number": template_number,
            "followup_step": followup_step,
        }

    # 4. Success → log it
    log_email_attempt(
        email=email, template_number=template_number,
        email_type=email_type, status="sent",
        error_message=None, followup_step=followup_step,
    )
    return {
        "status": "sent", "error": None, "email": email,
        "template_number": template_number, "followup_step": followup_step,
    }


def _decide_action(record, today):
    """
    Pure-logic decision: what should this record do today?

    Returns a dict:
      action: "send_new" | "send_followup" | "skip"
      reason: short human-readable string
      followup_step: int (only for send_followup; the step *about to be sent*, 1..N)
      due_in_days:   int (only for skip when not due yet)
    """
    # 1. Hard stop by status
    skip_reason = _should_skip_for_status(record)
    if skip_reason:
        return {"action": "skip", "reason": skip_reason}

    last_first_sent_iso = record.get("last_email_sent_at")
    followups_done      = int(record.get("followups_sent_count") or 0)
    max_followups       = int(record.get("max_followups") or 0)
    followup_days       = int(record.get("followup_days") or 0)

    # CASE A — first email
    if last_first_sent_iso is None:
        return {"action": "send_new", "reason": "First email"}

    # CASE B — cap reached
    if followups_done >= max_followups:
        return {"action": "skip", "reason": "Max follow-ups reached"}

    # CASE C — follow-up due check.
    # The next follow-up is due `followup_days` after the LAST email sent
    # (whether that was the first email or the previous follow-up).
    anchor_iso = record.get("last_followup_sent_at") or last_first_sent_iso
    anchor_date = _parse_iso(anchor_iso)
    if anchor_date is None:
        return {"action": "skip", "reason": "Could not parse last-sent date"}

    due_date = anchor_date + timedelta(days=followup_days)
    if today >= due_date:
        return {
            "action": "send_followup",
            "reason": f"Follow-up #{followups_done + 1} due",
            "followup_step": followups_done + 1,
        }

    days_left = (due_date - today).days
    return {
        "action": "skip",
        "reason": f"Not due ({days_left} day{'s' if days_left != 1 else ''} left)",
        "due_in_days": days_left,
    }


# =====================================================================
# Public API — used by app.py
# =====================================================================

def run_daily_campaign(progress_callback=None):
    """
    Iterates every active record and applies the 3-case logic.

    Returns:
        dict — campaign summary suitable for the UI dashboard.
    """
    summary = {
        "new_sent":       0,
        "followups_sent": 0,
        "failed":         0,
        "skipped":        0,
        "total":          0,
        "failures":       [],
    }

    records = get_all_records()
    summary["total"] = len(records)

    if not records:
        print("[Pipeline] No records to process.")
        return summary

    print(f"[Pipeline] 🚀 Starting daily campaign for {len(records)} record(s)...")
    today = datetime.utcnow().date()

    for idx, record in enumerate(records, start=1):
        if progress_callback:
            progress_callback(idx, len(records))

        rid = record["id"]
        decision = _decide_action(record, today)
        action = decision["action"]

        if action == "skip":
            print(f"[Pipeline] ⏭️  Record #{rid} ({record['email']}) → SKIP: {decision['reason']}")
            summary["skipped"] += 1
            continue

        if action == "send_new":
            print(f"[Pipeline] 📧 Record #{rid} ({record['email']}) → NEW EMAIL")
            result = _send_one(record, NEW, followup_step=0)
            if result["status"] == "sent":
                update_last_email_sent(rid)
                summary["new_sent"] += 1
            else:
                summary["failed"] += 1
                summary["failures"].append({
                    "email":           result["email"],
                    "template_number": result["template_number"],
                    "email_type":      NEW,
                    "followup_step":   0,
                    "error":           result["error"],
                })
            continue

        if action == "send_followup":
            step = decision["followup_step"]
            print(f"[Pipeline] 🔄 Record #{rid} ({record['email']}) → FOLLOW-UP #{step}")
            result = _send_one(record, FOLLOWUP, followup_step=step)
            if result["status"] == "sent":
                increment_followup_count(rid)
                # Auto-mark completed if this was the final follow-up.
                if step >= int(record.get("max_followups") or 0):
                    set_record_status(rid, STATUS_COMPLETED)
                summary["followups_sent"] += 1
            else:
                summary["failed"] += 1
                summary["failures"].append({
                    "email":           result["email"],
                    "template_number": result["template_number"],
                    "email_type":      FOLLOWUP,
                    "followup_step":   step,
                    "error":           result["error"],
                })

    # ---- Final summary ----
    print("\n" + "=" * 50)
    print("[Pipeline] 📊 CAMPAIGN COMPLETE")
    print(f"  New emails sent:    {summary['new_sent']}")
    print(f"  Follow-ups sent:    {summary['followups_sent']}")
    print(f"  Failed:             {summary['failed']}")
    print(f"  Skipped:            {summary['skipped']}")
    print(f"  Total processed:    {summary['total']}")
    print("=" * 50)

    return summary


def preview_emails():
    """
    Dry-run — what would the daily campaign do today?
    Returns a list of dicts, one per record, with the planned action.
    """
    previews = []
    records = get_all_records()
    today = datetime.utcnow().date()

    for record in records:
        decision = _decide_action(record, today)
        action = decision["action"]

        if action == "skip":
            previews.append({
                "email":         record["email"],
                "email_type":    "skip",
                "step":          record.get("followups_sent_count", 0),
                "subject":       "-",
                "body_preview":  "-",
                "status":        "skipped",
                "reason":        decision["reason"],
            })
            continue

        if action == "send_new":
            email_type = NEW
            step       = 0
        else:  # send_followup
            email_type = FOLLOWUP
            step       = decision["followup_step"]

        # Render to populate the preview (no sending)
        match_result = match_template(record, email_type)
        if not match_result["success"]:
            previews.append({
                "email":        record["email"],
                "email_type":   email_type,
                "step":         step,
                "subject":      "-",
                "body_preview": "-",
                "status":       "error",
                "reason":       match_result["error"],
            })
            continue

        merged = match_result["data"]
        merged["followup_step"] = step

        try:
            built = build_email(merged)
        except Exception as e:
            previews.append({
                "email":        record["email"],
                "email_type":   email_type,
                "step":         step,
                "subject":      "-",
                "body_preview": "-",
                "status":       "error",
                "reason":       f"Render error: {e}",
            })
            continue

        body = built["final_body"]
        previews.append({
            "email":        record["email"],
            "email_type":   email_type,
            "step":         step,
            "subject":      built["final_subject"],
            "body_preview": body[:100] + ("..." if len(body) > 100 else ""),
            "status":       "ready",
            "reason":       decision.get("reason", ""),
        })

    return previews
