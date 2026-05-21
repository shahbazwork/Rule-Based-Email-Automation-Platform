"""
NODE 4: Template Matcher
------------------------
Matches a record with the correct template based on email_type.

email_type can be:
  - 'new'      → uses record['template_number']
  - 'followup' → uses record['followup_template_number'] (same template re-sent)

Returns:
  - On success: {success: True, data: merged_record_and_template_dict}
  - On failure: {success: False, error: error_message_string}
"""

from nodes.db_store import get_template


def match_template(record, email_type):
    if email_type not in ("new", "followup"):
        return {
            "success": False,
            "error": f"Invalid email_type '{email_type}' (must be 'new' or 'followup')",
        }

    template_number = (
        record["template_number"]
        if email_type == "new"
        else record["followup_template_number"]
    )

    template = get_template(template_number)
    if template is None:
        return {
            "success": False,
            "error": f"No template found for template_number {template_number}",
        }

    merged = {
        # Jinja2 variables available in subject/body
        "person_name":   record["person_name"],
        "business_name": record["business_name"],
        "website_url":   record.get("website_url", ""),
        "email":         record["email"],
        # Identifying / housekeeping
        "record_id":     record["id"],
        "email_type":    email_type,
        # Template fields used by Email Builder
        "template_number": template["template_number"],
        "subject":         template["subject"],
        "body":            template["body"],
    }

    print(f"[Matcher] Record #{record['id']} → template #{template_number} ({email_type})")
    return {"success": True, "data": merged}
