"""
NODE 3: Database Store
----------------------
SQLite operations for the email automation system.
3 tables: records, templates, logs.

v2 changes:
- records.website_url           (new mandatory field)
- records.followups_sent_count  (counter, replaces old binary followup_sent)
- records.max_followups         (per-record cap, default 15)
- records.last_followup_sent_at (separate from first-email date)
- records.replied               (manual stop flag)
- records.sequence_status       (active | paused | completed | replied)
- delete_record() / delete_template() / bulk variants
- Automatic in-place migration for legacy DBs
"""

import os
import sqlite3
from datetime import datetime

DB_FOLDER = "database"
DB_PATH = os.path.join(DB_FOLDER, "email_automation.db")

DEFAULT_MAX_FOLLOWUPS = 15


# =====================================================================
# CONNECTION
# =====================================================================

def get_connection():
    """Open a new SQLite connection. Caller closes."""
    os.makedirs(DB_FOLDER, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# =====================================================================
# SCHEMA + MIGRATION
# =====================================================================

def _column_exists(cursor, table, column):
    cursor.execute(f"PRAGMA table_info({table})")
    return any(row[1] == column for row in cursor.fetchall())


def _migrate_records_table(cursor):
    """
    Add new columns to legacy records tables without dropping data.
    Safe to run on every startup.
    """
    migrations = [
        ("website_url",            "TEXT NOT NULL DEFAULT ''"),
        ("followups_sent_count",   "INTEGER NOT NULL DEFAULT 0"),
        ("max_followups",          f"INTEGER NOT NULL DEFAULT {DEFAULT_MAX_FOLLOWUPS}"),
        ("last_followup_sent_at",  "TEXT DEFAULT NULL"),
        ("replied",                "INTEGER NOT NULL DEFAULT 0"),
        ("sequence_status",        "TEXT NOT NULL DEFAULT 'active'"),
    ]

    for col, ddl in migrations:
        if not _column_exists(cursor, "records", col):
            cursor.execute(f"ALTER TABLE records ADD COLUMN {col} {ddl}")
            print(f"[DB][migration] Added records.{col}")

    # If legacy 'followup_sent' flag exists with value=1, promote it to count=1
    # and mark such records as completed so the new pipeline ignores them.
    if _column_exists(cursor, "records", "followup_sent"):
        cursor.execute("""
            UPDATE records
            SET followups_sent_count = 1
            WHERE followup_sent = 1 AND followups_sent_count = 0
        """)
        cursor.execute("""
            UPDATE records
            SET sequence_status = 'completed'
            WHERE followup_sent = 1
              AND sequence_status = 'active'
              AND followups_sent_count >= 1
        """)


def init_db():
    """Create DB folder, tables (if missing), and run migrations."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS records (
            id                        INTEGER PRIMARY KEY AUTOINCREMENT,
            person_name               TEXT NOT NULL,
            business_name             TEXT NOT NULL,
            website_url               TEXT NOT NULL DEFAULT '',
            email                     TEXT NOT NULL,
            template_number           INTEGER NOT NULL,
            followup_template_number  INTEGER NOT NULL,
            followup_days             INTEGER NOT NULL,
            last_email_sent_at        TEXT DEFAULT NULL,
            last_followup_sent_at     TEXT DEFAULT NULL,
            followups_sent_count      INTEGER NOT NULL DEFAULT 0,
            max_followups             INTEGER NOT NULL DEFAULT {DEFAULT_MAX_FOLLOWUPS},
            replied                   INTEGER NOT NULL DEFAULT 0,
            sequence_status           TEXT NOT NULL DEFAULT 'active'
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS templates (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            template_number INTEGER UNIQUE NOT NULL,
            subject         TEXT NOT NULL,
            body            TEXT NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS logs (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            email           TEXT NOT NULL,
            template_number INTEGER NOT NULL,
            email_type      TEXT NOT NULL,
            status          TEXT NOT NULL,
            error_message   TEXT,
            timestamp       TEXT NOT NULL,
            followup_step   INTEGER NOT NULL DEFAULT 0
        )
    """)

    # Migrate legacy DBs in-place.
    _migrate_records_table(cursor)
    if not _column_exists(cursor, "logs", "followup_step"):
        cursor.execute("ALTER TABLE logs ADD COLUMN followup_step INTEGER NOT NULL DEFAULT 0")
        print("[DB][migration] Added logs.followup_step")

    conn.commit()
    conn.close()
    print(f"[DB] Initialized at: {DB_PATH}")


# =====================================================================
# RECORDS — WRITE
# =====================================================================

def store_records(records_list):
    """Insert validated records. Returns count inserted."""
    if not records_list:
        return 0

    conn = get_connection()
    cursor = conn.cursor()

    sql = """
        INSERT INTO records (
            person_name, business_name, website_url, email,
            template_number, followup_template_number, followup_days,
            max_followups
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """

    inserted = 0
    for r in records_list:
        cursor.execute(sql, (
            r["person_name"],
            r["business_name"],
            r["website_url"],
            r["email"],
            int(r["template_number"]),
            int(r["followup_template_number"]),
            int(r["followup_days"]),
            int(r.get("max_followups", DEFAULT_MAX_FOLLOWUPS)),
        ))
        inserted += 1

    conn.commit()
    conn.close()
    print(f"[DB] Inserted {inserted} record(s).")
    return inserted


def update_last_email_sent(record_id):
    """Mark the FIRST email as sent (UTC ISO)."""
    conn = get_connection()
    conn.execute(
        "UPDATE records SET last_email_sent_at = ? WHERE id = ?",
        (datetime.utcnow().isoformat(), record_id),
    )
    conn.commit()
    conn.close()


def increment_followup_count(record_id):
    """
    Increment followups_sent_count, stamp last_followup_sent_at,
    and mark sequence_status='completed' if cap reached.
    """
    now = datetime.utcnow().isoformat()
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        UPDATE records
        SET followups_sent_count = followups_sent_count + 1,
            last_followup_sent_at = ?
        WHERE id = ?
    """, (now, record_id))
    cur.execute("""
        UPDATE records
        SET sequence_status = 'completed'
        WHERE id = ? AND followups_sent_count >= max_followups
    """, (record_id,))
    conn.commit()
    conn.close()


def set_record_status(record_id, status):
    """status: 'active' | 'paused' | 'completed' | 'replied'."""
    if status not in ("active", "paused", "completed", "replied"):
        raise ValueError(f"Invalid status: {status}")

    conn = get_connection()
    cur = conn.cursor()
    if status == "replied":
        cur.execute(
            "UPDATE records SET sequence_status = 'replied', replied = 1 WHERE id = ?",
            (record_id,),
        )
    elif status == "active":
        # Reactivating clears the replied flag.
        cur.execute(
            "UPDATE records SET sequence_status = 'active', replied = 0 WHERE id = ?",
            (record_id,),
        )
    else:
        cur.execute(
            "UPDATE records SET sequence_status = ? WHERE id = ?",
            (status, record_id),
        )
    conn.commit()
    conn.close()


def reset_record_sequence(record_id):
    """Reset a record so the sequence runs again from scratch."""
    conn = get_connection()
    conn.execute("""
        UPDATE records
        SET last_email_sent_at = NULL,
            last_followup_sent_at = NULL,
            followups_sent_count = 0,
            replied = 0,
            sequence_status = 'active'
        WHERE id = ?
    """, (record_id,))
    conn.commit()
    conn.close()


def update_record_followup_settings(record_id, followup_days=None, max_followups=None):
    """Allow editing the cadence and cap from the UI without re-uploading Excel."""
    if followup_days is None and max_followups is None:
        return
    conn = get_connection()
    cur = conn.cursor()
    if followup_days is not None:
        cur.execute("UPDATE records SET followup_days = ? WHERE id = ?",
                    (int(followup_days), record_id))
    if max_followups is not None:
        cur.execute("UPDATE records SET max_followups = ? WHERE id = ?",
                    (int(max_followups), record_id))
    conn.commit()
    conn.close()


# =====================================================================
# RECORDS — DELETE
# =====================================================================

def delete_record(record_id):
    """Delete a single record by id. Returns True if a row was removed."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM records WHERE id = ?", (record_id,))
    deleted = cur.rowcount
    conn.commit()
    conn.close()
    print(f"[DB] Deleted record id={record_id} ({deleted} row).")
    return deleted > 0


def delete_records_bulk(record_ids):
    """Delete many records in one transaction. Returns count deleted."""
    if not record_ids:
        return 0
    ids = [int(i) for i in record_ids]
    conn = get_connection()
    cur = conn.cursor()
    placeholders = ",".join("?" * len(ids))
    cur.execute(f"DELETE FROM records WHERE id IN ({placeholders})", ids)
    deleted = cur.rowcount
    conn.commit()
    conn.close()
    print(f"[DB] Bulk-deleted {deleted} record(s).")
    return deleted


def delete_all_records():
    """Wipe the entire records table (irreversible)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM records")
    cur.execute("DELETE FROM sqlite_sequence WHERE name = 'records'")
    deleted = cur.rowcount
    conn.commit()
    conn.close()
    print("[DB] All records wiped.")
    return deleted


# =====================================================================
# RECORDS — READ
# =====================================================================

def get_all_records():
    conn = get_connection()
    rows = conn.execute("SELECT * FROM records ORDER BY id").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_record_by_id(record_id):
    conn = get_connection()
    row = conn.execute(
        "SELECT * FROM records WHERE id = ?", (record_id,)
    ).fetchone()
    conn.close()
    return dict(row) if row else None


# =====================================================================
# TEMPLATES — WRITE
# =====================================================================

def store_template(template_dict):
    conn = get_connection()
    conn.execute("""
        INSERT OR REPLACE INTO templates (template_number, subject, body)
        VALUES (?, ?, ?)
    """, (
        int(template_dict["template_number"]),
        template_dict["subject"],
        template_dict["body"],
    ))
    conn.commit()
    conn.close()
    print(f"[DB] Template #{template_dict['template_number']} stored.")
    return template_dict["template_number"]


# =====================================================================
# TEMPLATES — DELETE
# =====================================================================

def delete_template(template_number):
    """Delete a template by its template_number."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM templates WHERE template_number = ?",
                (int(template_number),))
    deleted = cur.rowcount
    conn.commit()
    conn.close()
    print(f"[DB] Deleted template #{template_number} ({deleted} row).")
    return deleted > 0


def delete_templates_bulk(template_numbers):
    if not template_numbers:
        return 0
    nums = [int(n) for n in template_numbers]
    conn = get_connection()
    cur = conn.cursor()
    placeholders = ",".join("?" * len(nums))
    cur.execute(
        f"DELETE FROM templates WHERE template_number IN ({placeholders})",
        nums,
    )
    deleted = cur.rowcount
    conn.commit()
    conn.close()
    print(f"[DB] Bulk-deleted {deleted} template(s).")
    return deleted


def delete_all_templates():
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM templates")
    cur.execute("DELETE FROM sqlite_sequence WHERE name = 'templates'")
    deleted = cur.rowcount
    conn.commit()
    conn.close()
    return deleted


def template_is_in_use(template_number):
    """
    Returns counts so the UI can warn before deletion.
    """
    tn = int(template_number)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM records WHERE template_number = ?", (tn,))
    as_first = cur.fetchone()[0]
    cur.execute(
        "SELECT COUNT(*) FROM records WHERE followup_template_number = ?", (tn,)
    )
    as_followup = cur.fetchone()[0]
    conn.close()
    return {
        "as_first": as_first,
        "as_followup": as_followup,
        "total": as_first + as_followup,
    }


# =====================================================================
# TEMPLATES — READ
# =====================================================================

def get_template(template_number):
    conn = get_connection()
    row = conn.execute(
        "SELECT * FROM templates WHERE template_number = ?",
        (int(template_number),),
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def get_all_templates():
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM templates ORDER BY template_number"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# =====================================================================
# LOGS
# =====================================================================

def insert_log(email, template_number, email_type, status,
               error_message=None, followup_step=0):
    conn = get_connection()
    conn.execute("""
        INSERT INTO logs (
            email, template_number, email_type, status,
            error_message, timestamp, followup_step
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        email,
        int(template_number),
        email_type,
        status,
        error_message,
        datetime.utcnow().isoformat(),
        int(followup_step),
    ))
    conn.commit()
    conn.close()


def get_all_logs():
    conn = get_connection()
    rows = conn.execute("SELECT * FROM logs ORDER BY timestamp DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_failed_logs():
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM logs WHERE status = 'failed' ORDER BY timestamp DESC"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def delete_all_logs():
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM logs")
    cur.execute("DELETE FROM sqlite_sequence WHERE name = 'logs'")
    deleted = cur.rowcount
    conn.commit()
    conn.close()
    return deleted
