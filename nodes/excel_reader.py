"""
NODE 1: Excel Reader
--------------------
Reads .xlsx file uploaded via UI and validates all rows.
Raises clear errors if validation fails — never skips bad rows silently.

v2 changes:
- 'website_url' is now a required column (placed after 'business_name')
- Optional 'max_followups' column (defaults to 15 if missing)
"""

import re
import pandas as pd

# Required columns (in any order — but ALL must exist).
# `website_url` is the new mandatory field.
REQUIRED_COLUMNS = [
    "person_name",
    "business_name",
    "website_url",
    "email",
    "template_number",
    "followup_template_number",
    "followup_days",
]

# Optional columns: if present, used; if missing, defaults applied.
OPTIONAL_COLUMNS = ["max_followups"]

DEFAULT_MAX_FOLLOWUPS = 15
HARD_MAX_FOLLOWUPS    = 15  # cap users cannot exceed
MIN_FOLLOWUP_DAYS     = 1
MAX_FOLLOWUP_DAYS     = 365  # sanity bound

EMAIL_REGEX   = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
# Permissive URL check: http(s):// OR bare-domain like example.com / sub.example.co.uk
URL_REGEX     = re.compile(
    r"^(https?://[^\s]+|[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+(?:/[^\s]*)?)$"
)


def _normalize_url(url):
    """Add https:// if missing — keeps DB values canonical."""
    if not url:
        return ""
    return url if re.match(r"^https?://", url, re.IGNORECASE) else f"https://{url}"


def read_excel(file_path):
    """
    Parse and validate an Excel file.

    Returns:
        list of dict: clean, validated records ready for the DB.

    Raises:
        ValueError: on any validation failure (clear, user-facing message).
    """

    # ---------- 1. Read ----------
    try:
        df = pd.read_excel(file_path, engine="openpyxl")
    except Exception as e:
        raise ValueError(f"❌ Could not read Excel file. Reason: {e}")

    if df.empty:
        raise ValueError("❌ The Excel file has no data rows.")

    # ---------- 2. Required column presence ----------
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(
            f"❌ Missing required column(s): {', '.join(missing)}.\n"
            f"Required columns are: {', '.join(REQUIRED_COLUMNS)}"
        )

    has_max_followups_col = "max_followups" in df.columns

    # ---------- 3. Row-by-row validation ----------
    records = []
    for index, row in df.iterrows():
        row_num = index + 2  # +2 because pandas is 0-indexed and row 1 = header

        # 3a — no empty required values
        for col in REQUIRED_COLUMNS:
            value = row[col]
            if pd.isna(value) or str(value).strip() == "":
                raise ValueError(
                    f"❌ Row {row_num}: Column '{col}' is empty. "
                    f"All required fields must have a value."
                )

        person_name   = str(row["person_name"]).strip()
        business_name = str(row["business_name"]).strip()
        website_url   = str(row["website_url"]).strip()
        email         = str(row["email"]).strip()

        # 3b — email format
        if not EMAIL_REGEX.match(email):
            raise ValueError(f"❌ Row {row_num}: Invalid email format → '{email}'")

        # 3c — URL format (permissive: bare-domain or full URL)
        if not URL_REGEX.match(website_url):
            raise ValueError(
                f"❌ Row {row_num}: Invalid website_url → '{website_url}'. "
                "Use 'example.com' or 'https://example.com'."
            )
        website_url = _normalize_url(website_url)

        # 3d — template numbers
        try:
            template_number = int(row["template_number"])
        except (ValueError, TypeError):
            raise ValueError(
                f"❌ Row {row_num}: 'template_number' must be an integer "
                f"(got '{row['template_number']}')"
            )

        try:
            followup_template_number = int(row["followup_template_number"])
        except (ValueError, TypeError):
            raise ValueError(
                f"❌ Row {row_num}: 'followup_template_number' must be an integer "
                f"(got '{row['followup_template_number']}')"
            )

        # 3e — followup_days
        try:
            followup_days = int(row["followup_days"])
        except (ValueError, TypeError):
            raise ValueError(
                f"❌ Row {row_num}: 'followup_days' must be an integer "
                f"(got '{row['followup_days']}')"
            )

        if not (MIN_FOLLOWUP_DAYS <= followup_days <= MAX_FOLLOWUP_DAYS):
            raise ValueError(
                f"❌ Row {row_num}: 'followup_days' must be between "
                f"{MIN_FOLLOWUP_DAYS} and {MAX_FOLLOWUP_DAYS} (got {followup_days})"
            )

        # 3f — optional max_followups (capped at 15)
        if has_max_followups_col and not pd.isna(row["max_followups"]) \
                and str(row["max_followups"]).strip() != "":
            try:
                max_followups = int(row["max_followups"])
            except (ValueError, TypeError):
                raise ValueError(
                    f"❌ Row {row_num}: 'max_followups' must be an integer "
                    f"(got '{row['max_followups']}')"
                )
            if not (1 <= max_followups <= HARD_MAX_FOLLOWUPS):
                raise ValueError(
                    f"❌ Row {row_num}: 'max_followups' must be between 1 "
                    f"and {HARD_MAX_FOLLOWUPS} (got {max_followups})"
                )
        else:
            max_followups = DEFAULT_MAX_FOLLOWUPS

        records.append({
            "person_name":              person_name,
            "business_name":            business_name,
            "website_url":              website_url,
            "email":                    email,
            "template_number":          template_number,
            "followup_template_number": followup_template_number,
            "followup_days":            followup_days,
            "max_followups":            max_followups,
        })

    print(f"[ExcelReader] Validated {len(records)} record(s).")
    return records
