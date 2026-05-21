"""
NODE 2: Template Loader
-----------------------
Reads a .docx file and extracts:
  - Paragraph 1: "Template Number: {integer}"
  - Paragraph 2: "Subject: {text}"
  - Paragraphs 3+: body text joined with newlines

Returns a dict ready for Database Store (Operation B).
"""

from docx import Document


def load_template(file_path):
    """
    Parse a .docx template file.

    Args:
        file_path (str): Path to the .docx file (or file-like object from Streamlit)

    Returns:
        dict: {
            "template_number": int,
            "subject": str,
            "body": str
        }

    Raises:
        ValueError: with a clear, user-friendly message if format is wrong.
    """

    # ---------- 1. Open the file ----------
    try:
        doc = Document(file_path)
    except Exception as e:
        raise ValueError(f"❌ Could not read Word file. Reason: {e}")

    # ---------- 2. Extract all non-empty paragraphs as plain strings ----------
    paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip() != ""]

    if len(paragraphs) < 3:
        raise ValueError(
            "❌ Template file must have at least 3 paragraphs:\n"
            "  Paragraph 1: 'Template Number: {integer}'\n"
            "  Paragraph 2: 'Subject: {text}'\n"
            "  Paragraph 3+: body text"
        )

    # ---------- 3. Parse Paragraph 1 — Template Number ----------
    first_line = paragraphs[0]
    if not first_line.lower().startswith("template number:"):
        raise ValueError(
            f"❌ Paragraph 1 must start with 'Template Number:' "
            f"(got: '{first_line}')"
        )

    # Strip the label and parse the number
    number_text = first_line.split(":", 1)[1].strip()
    try:
        template_number = int(number_text)
    except ValueError:
        raise ValueError(
            f"❌ Paragraph 1: 'Template Number' must be a valid integer "
            f"(got: '{number_text}')"
        )

    # ---------- 4. Parse Paragraph 2 — Subject ----------
    second_line = paragraphs[1]
    if not second_line.lower().startswith("subject:"):
        raise ValueError(
            f"❌ Paragraph 2 must start with 'Subject:' "
            f"(got: '{second_line}')"
        )

    subject = second_line.split(":", 1)[1].strip()
    if subject == "":
        raise ValueError("❌ Paragraph 2: 'Subject' cannot be empty.")

    # ---------- 5. Build Body — Paragraphs 3 onward ----------
    body_paragraphs = paragraphs[2:]
    if not body_paragraphs:
        raise ValueError("❌ Template body is empty (no paragraphs after Subject).")

    body = "\n".join(body_paragraphs)

    # ---------- 6. Return the parsed template ----------
    result = {
        "template_number": template_number,
        "subject": subject,
        "body": body,
    }

    print(f"[TemplateLoader] Successfully loaded template #{template_number}")
    return result