"""
NODE 5: Email Builder
---------------------
Takes the merged dict from Template Matcher (record + template) and
renders Jinja2 placeholders to produce the final email subject and body.

Available Jinja2 variables:
  {{ person_name }}    — recipient's name
  {{ business_name }}  — their company
  {{ website_url }}    — their website URL (new in v2)
  {{ email }}          — recipient's email
  {{ followup_step }}  — only present for follow-ups (1..max_followups)
"""

from jinja2 import Template


def build_email(merged_data):
    """
    Render the email subject and body using Jinja2.

    Raises:
        ValueError: if Jinja2 parsing or rendering fails.
    """
    try:
        subject_template = Template(merged_data["subject"])
        body_template    = Template(merged_data["body"])
    except Exception as e:
        raise ValueError(f"❌ Invalid Jinja2 syntax in template: {e}")

    context = {
        "person_name":   merged_data["person_name"],
        "business_name": merged_data["business_name"],
        "website_url":   merged_data.get("website_url", ""),
        "email":         merged_data["email"],
        # Optional: only meaningful for follow-ups, harmless for first emails.
        "followup_step": merged_data.get("followup_step", 0),
    }

    try:
        final_subject = subject_template.render(**context)
        final_body    = body_template.render(**context)
    except Exception as e:
        raise ValueError(f"❌ Failed to render template: {e}")

    print(f"[EmailBuilder] Built email for {merged_data['email']} → '{final_subject}'")
    return {"final_subject": final_subject, "final_body": final_body}
