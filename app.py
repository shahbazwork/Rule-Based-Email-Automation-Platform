"""
Email Automation Dashboard — Streamlit Entry Point (v2)
-------------------------------------------------------
Adds:
  - website_url column support
  - Delete buttons (records + templates)
  - 15-step repeating follow-up system with custom cadence
  - Per-record sequence status (active / paused / completed / replied)
"""

import os
import pandas as pd
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

from nodes.db_store import (
    init_db,
    # records
    store_records, get_all_records, get_record_by_id,
    delete_record, delete_records_bulk, delete_all_records,
    set_record_status, reset_record_sequence,
    update_record_followup_settings,
    # templates
    store_template, get_all_templates,
    delete_template, delete_templates_bulk, delete_all_templates,
    template_is_in_use,
    # logs
    get_all_logs, get_failed_logs, delete_all_logs,
    DEFAULT_MAX_FOLLOWUPS,
)
from nodes.excel_reader import read_excel
from nodes.template_loader import load_template
from nodes.matcher import match_template
from nodes.email_builder import build_email
from nodes.email_sender import send_email
from nodes.logger_node import log_email_attempt
from pipeline import preview_emails, run_daily_campaign


# =====================================================
# PAGE CONFIG
# =====================================================
st.set_page_config(
    page_title="Email Automation Dashboard",
    page_icon="📧",
    layout="wide",
    initial_sidebar_state="expanded",
)
init_db()


# =====================================================
# SIDEBAR
# =====================================================
with st.sidebar:
    st.title("📧 Email Automation")
    st.caption("n8n-style pipeline · 15-step follow-ups")
    st.divider()

    st.subheader("📊 Database Stats")
    all_records   = get_all_records()
    all_templates = get_all_templates()
    all_logs      = get_all_logs()

    col1, col2, col3 = st.columns(3)
    col1.metric("Records",   len(all_records))
    col2.metric("Templates", len(all_templates))
    col3.metric("Logs",      len(all_logs))

    # Sequence breakdown
    active    = sum(1 for r in all_records if r.get("sequence_status") == "active")
    paused    = sum(1 for r in all_records if r.get("sequence_status") == "paused")
    completed = sum(1 for r in all_records if r.get("sequence_status") == "completed")
    replied   = sum(1 for r in all_records if r.get("sequence_status") == "replied")
    st.caption(f"🟢 Active: {active}   ⏸ Paused: {paused}   ✅ Done: {completed}   💬 Replied: {replied}")

    st.divider()
    st.subheader("⚙️ Configuration")
    st.text(f"Sender: {os.getenv('SMTP_USER', 'Not configured')}")
    st.text(f"SMTP:   {os.getenv('SMTP_HOST', '?')}:{os.getenv('SMTP_PORT', '?')}")

    st.divider()
    st.caption("📌 Daily Workflow:")
    st.caption("1. Upload Excel (records)")
    st.caption("2. Upload Word templates (first + follow-up)")
    st.caption("3. Click 'Run Daily Campaign'")
    st.caption("4. Mark replies / pause sequences as needed")
    st.caption("5. Review logs")


# =====================================================
# MAIN HEADER
# =====================================================
st.title("📧 Email Automation Dashboard")
st.caption("Upload data, run daily campaigns, send up to 15 automatic follow-ups.")


# =====================================================
# TABS
# =====================================================
tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
    "📥 Upload Data",
    "📄 Upload Templates",
    "🚀 Run Campaign",
    "🔄 Follow-ups",
    "📋 Logs",
    "📖 How It Works",
])


# =====================================================
# TAB 1 — Upload Data
# =====================================================
with tab1:
    st.header("📥 Upload Records (Excel)")
    st.caption("Upload an .xlsx file with recipient info. All 7 required columns must be present.")

    with st.expander("📋 Required columns"):
        st.markdown(
            "| Column | Type | Description |\n"
            "|--------|------|-------------|\n"
            "| `person_name` | text | Recipient's full name |\n"
            "| `business_name` | text | Their company / business |\n"
            "| **`website_url`** | text | **NEW — their website (e.g. `example.com` or full URL)** |\n"
            "| `email` | text | Recipient's email address |\n"
            "| `template_number` | integer | Template ID for the first email |\n"
            "| `followup_template_number` | integer | Template ID for follow-ups (the SAME template is reused for every follow-up) |\n"
            "| `followup_days` | integer | Days BETWEEN follow-ups (>=1) |\n"
            "| `max_followups` | integer | *Optional* — max follow-ups (1–15, default 15) |"
        )
        st.info(
            "💡 The follow-up system uses **one** template, sent repeatedly every "
            "`followup_days` days, up to `max_followups` times (capped at 15)."
        )

    uploaded_excel = st.file_uploader(
        "Choose an Excel file",
        type=["xlsx"],
        key="excel_uploader",
    )

    if uploaded_excel is not None:
        try:
            records = read_excel(uploaded_excel)
            st.success(f"✅ Successfully parsed {len(records)} record(s)")
            st.subheader("Preview")
            st.dataframe(records, use_container_width=True, hide_index=True)

            st.divider()
            c1, c2 = st.columns([1, 3])
            with c1:
                if st.button("💾 Confirm and Save", type="primary", key="save_records"):
                    try:
                        n = store_records(records)
                        st.success(f"✅ Saved {n} record(s) to the database!")
                        st.balloons()
                        st.rerun()
                    except Exception as e:
                        st.error(f"❌ Failed to save: {e}")
            with c2:
                st.caption("Click to insert these records into the database.")

        except ValueError as e:
            st.error(str(e))
        except Exception as e:
            st.error(f"❌ Unexpected error: {e}")
    else:
        st.info("👆 Upload an Excel file to get started.")

    st.divider()
    st.subheader("📊 Records currently in database")

    if not all_records:
        st.info("No records in database yet.")
    else:
        # Build display-friendly DataFrame
        df = pd.DataFrame(all_records)
        # Reorder columns for readability
        preferred_order = [
            "id", "person_name", "business_name", "website_url", "email",
            "template_number", "followup_template_number", "followup_days",
            "followups_sent_count", "max_followups", "sequence_status",
            "last_email_sent_at", "last_followup_sent_at",
        ]
        cols = [c for c in preferred_order if c in df.columns] + \
               [c for c in df.columns if c not in preferred_order]
        st.dataframe(df[cols], use_container_width=True, hide_index=True)

        st.divider()
        st.subheader("🗑️ Delete records")

        del_col1, del_col2 = st.columns([2, 1])
        with del_col1:
            id_options = [f"#{r['id']} — {r['email']}" for r in all_records]
            id_map     = {f"#{r['id']} — {r['email']}": r["id"] for r in all_records}
            selected   = st.multiselect(
                "Select records to delete",
                options=id_options,
                key="records_to_delete",
                help="Hold Ctrl/Cmd to select multiple",
            )

        with del_col2:
            st.write("")  # vertical spacer
            st.write("")
            if selected:
                if st.button(
                    f"🗑️ Delete {len(selected)} record(s)",
                    type="primary",
                    key="delete_selected_records",
                    use_container_width=True,
                ):
                    ids = [id_map[s] for s in selected]
                    n = delete_records_bulk(ids)
                    st.success(f"✅ Deleted {n} record(s).")
                    st.rerun()
            else:
                st.button(
                    "🗑️ Delete selected",
                    disabled=True,
                    use_container_width=True,
                    key="delete_records_disabled",
                )

        with st.expander("⚠️ Danger zone — delete ALL records"):
            confirm = st.checkbox(
                "Yes, I understand this will permanently delete all records.",
                key="confirm_delete_all_records",
            )
            if st.button(
                "🔥 Delete ALL records",
                disabled=not confirm,
                key="delete_all_records_btn",
            ):
                n = delete_all_records()
                st.success(f"✅ Deleted {n} record(s).")
                st.rerun()


# =====================================================
# TAB 2 — Upload Templates
# =====================================================
with tab2:
    st.header("📄 Upload Word Templates")
    st.caption(
        "Upload .docx templates. The first-email template and the follow-up template "
        "both use the same format — upload them separately."
    )

    with st.expander("📋 Template format (strict paragraph order)"):
        st.code(
            "Paragraph 1: Template Number: 1\n"
            "Paragraph 2: Subject: Hello {{ person_name }}\n"
            "Paragraph 3: Dear {{ person_name }},\n"
            "Paragraph 4: I noticed {{ business_name }} at {{ website_url }} ...\n"
            "Paragraph 5: Best regards, The Team",
            language=None,
        )
        st.markdown(
            "**Available variables:**\n\n"
            "- `{{ person_name }}` — recipient's name\n"
            "- `{{ business_name }}` — their company\n"
            "- `{{ website_url }}` — **NEW** their website URL\n"
            "- `{{ email }}` — recipient's email\n"
            "- `{{ followup_step }}` — follow-up iteration (1..15), 0 for the first email"
        )

    uploaded_docx = st.file_uploader(
        "Choose a Word file",
        type=["docx"],
        key="docx_uploader",
    )

    if uploaded_docx is not None:
        try:
            template = load_template(uploaded_docx)
            st.success(f"✅ Successfully parsed Template #{template['template_number']}")
            st.subheader("Preview")

            ca, cb = st.columns([1, 4])
            ca.metric("Template Number", template["template_number"])
            cb.text_input(
                "Subject",
                value=template["subject"],
                disabled=True,
                key=f"prev_subject_{template['template_number']}",
            )
            st.text_area(
                "Body",
                value=template["body"],
                height=200,
                disabled=True,
                key=f"prev_body_{template['template_number']}",
            )

            st.divider()
            c1, c2 = st.columns([1, 3])
            with c1:
                if st.button("💾 Confirm and Save", type="primary", key="save_template"):
                    try:
                        store_template(template)
                        st.success(
                            f"✅ Template #{template['template_number']} saved! "
                            f"(Existing template with same number was replaced.)"
                        )
                        st.balloons()
                        st.rerun()
                    except Exception as e:
                        st.error(f"❌ Failed to save: {e}")
            with c2:
                st.caption("If a template with this number already exists, it will be replaced.")

        except ValueError as e:
            st.error(str(e))
        except Exception as e:
            st.error(f"❌ Unexpected error: {e}")
    else:
        st.info("👆 Upload a Word file to get started.")

    st.divider()
    st.subheader("📊 Templates currently in database")

    if not all_templates:
        st.info("No templates in database yet.")
    else:
        for t in all_templates:
            with st.expander(f"📄 Template #{t['template_number']} — {t['subject']}"):
                st.text(f"Subject: {t['subject']}")
                st.text("Body:")
                st.code(t["body"], language=None)

                usage = template_is_in_use(t["template_number"])
                if usage["total"] > 0:
                    st.caption(
                        f"🔗 Used by {usage['total']} record(s): "
                        f"{usage['as_first']} as first email, "
                        f"{usage['as_followup']} as follow-up."
                    )
                else:
                    st.caption("🔗 Not referenced by any record.")

                # Per-template delete button
                del_key = f"del_template_{t['template_number']}"
                confirm_key = f"confirm_del_template_{t['template_number']}"
                colA, colB = st.columns([3, 1])
                with colA:
                    confirm = st.checkbox(
                        "Confirm delete (irreversible)",
                        key=confirm_key,
                    )
                with colB:
                    if st.button(
                        "🗑️ Delete",
                        key=del_key,
                        disabled=not confirm,
                        type="primary",
                        use_container_width=True,
                    ):
                        delete_template(t["template_number"])
                        st.success(f"✅ Deleted template #{t['template_number']}.")
                        st.rerun()

        st.divider()
        st.subheader("🗑️ Bulk-delete templates")

        tcol1, tcol2 = st.columns([2, 1])
        with tcol1:
            t_options = [f"#{t['template_number']} — {t['subject']}" for t in all_templates]
            t_map     = {f"#{t['template_number']} — {t['subject']}": t["template_number"]
                         for t in all_templates}
            t_sel     = st.multiselect(
                "Select templates to delete",
                options=t_options,
                key="templates_to_delete",
            )
        with tcol2:
            st.write("")
            st.write("")
            if t_sel:
                if st.button(
                    f"🗑️ Delete {len(t_sel)} template(s)",
                    type="primary",
                    key="bulk_delete_templates",
                    use_container_width=True,
                ):
                    n = delete_templates_bulk([t_map[s] for s in t_sel])
                    st.success(f"✅ Deleted {n} template(s).")
                    st.rerun()
            else:
                st.button("🗑️ Delete selected", disabled=True,
                          use_container_width=True,
                          key="bulk_delete_templates_disabled")

        with st.expander("⚠️ Danger zone — delete ALL templates"):
            confirm_all = st.checkbox(
                "Yes, I understand this will permanently delete every template.",
                key="confirm_delete_all_templates",
            )
            if st.button(
                "🔥 Delete ALL templates",
                disabled=not confirm_all,
                key="delete_all_templates_btn",
            ):
                n = delete_all_templates()
                st.success(f"✅ Deleted {n} template(s).")
                st.rerun()


# =====================================================
# TAB 3 — Run Campaign
# =====================================================
with tab3:
    st.header("🚀 Run Daily Campaign")
    st.caption("Preview the queue, or run the daily campaign now.")

    with st.expander("📖 How the daily campaign works"):
        st.markdown(
            "For each **active** record:\n\n"
            "**CASE A — never emailed** → send first email (`template_number`)\n\n"
            "**CASE B — follow-up due** → if `today ≥ last_sent + followup_days`:\n"
            "- Send follow-up using `followup_template_number` (always the same template)\n"
            "- Increment `followups_sent_count`\n"
            "- Repeat every `followup_days` days, up to `max_followups` times\n\n"
            "**CASE C — stopped** → skip if status is `paused`, `replied`, or `completed`."
        )

    has_records   = len(all_records)   > 0
    has_templates = len(all_templates) > 0

    if not has_records:
        st.warning("⚠️ No records in database. Upload an Excel file in Tab 1 first.")
    elif not has_templates:
        st.warning("⚠️ No templates in database. Upload Word files in Tab 2 first.")
    else:
        st.divider()
        c1, c2 = st.columns(2)
        with c1:
            preview_clicked = st.button(
                "👁️ Preview Emails",
                use_container_width=True,
                key="preview_btn",
                help="See what would be sent — no emails will actually go out",
            )
        with c2:
            run_clicked = st.button(
                "🚀 Run Daily Campaign",
                type="primary",
                use_container_width=True,
                key="run_btn",
                help="Send all pending emails now (REAL emails will be sent!)",
            )

        st.divider()

        # ---------- PREVIEW ----------
        if preview_clicked:
            with st.spinner("Generating previews..."):
                previews = preview_emails()

            if not previews:
                st.info("No records to preview.")
            else:
                ready   = sum(1 for p in previews if p["status"] == "ready")
                skipped = sum(1 for p in previews if p["status"] == "skipped")
                errors  = sum(1 for p in previews if p["status"] == "error")

                st.success(
                    f"✅ Preview complete: {ready} ready, {skipped} skipped, {errors} errors"
                )

                rows = []
                for p in previews:
                    badge = (
                        "🟢 Ready"   if p["status"] == "ready"
                        else "🟡 Skipped" if p["status"] == "skipped"
                        else "🔴 Error"
                    )
                    step_label = ""
                    if p["email_type"] == "followup":
                        step_label = f"Follow-up #{p.get('step', '?')}"
                    elif p["email_type"] == "new":
                        step_label = "First email"
                    else:
                        step_label = "—"
                    rows.append({
                        "Email":   p["email"],
                        "Action":  step_label,
                        "Status":  badge,
                        "Subject": p["subject"],
                        "Body (100 chars)": p["body_preview"],
                        "Note":    p["reason"] or "—",
                    })
                st.dataframe(rows, use_container_width=True, hide_index=True)

        # ---------- RUN ----------
        if run_clicked:
            st.warning("⚠️ Sending real emails... do not close this tab.")
            progress_bar = st.progress(0, text="Starting campaign...")
            status_box   = st.empty()

            def progress_callback(current, total):
                progress_bar.progress(
                    current / total,
                    text=f"Processing record {current} of {total}...",
                )

            summary = run_daily_campaign(progress_callback=progress_callback)

            progress_bar.progress(1.0, text="Campaign complete!")
            status_box.success("✅ Campaign finished")

            st.divider()
            st.subheader("📊 Campaign Summary")
            sc1, sc2, sc3, sc4, sc5 = st.columns(5)
            sc1.metric("📧 New sent",     summary["new_sent"])
            sc2.metric("🔄 Follow-ups",   summary["followups_sent"])
            sc3.metric("❌ Failed",       summary["failed"])
            sc4.metric("⏭️ Skipped",      summary["skipped"])
            sc5.metric("📋 Total",        summary["total"])

            if summary["failures"]:
                with st.expander(f"❌ Failed emails ({len(summary['failures'])})", expanded=True):
                    for f in summary["failures"]:
                        step = f.get("followup_step", 0)
                        step_text = f" (step #{step})" if step else ""
                        st.error(
                            f"**{f['email']}** ({f['email_type']}{step_text}, "
                            f"template #{f['template_number']})\n\n"
                            f"Reason: {f['error']}"
                        )
            else:
                st.success("🎉 No failures!")
            st.balloons()


# =====================================================
# TAB 4 — Follow-up Sequence Management (NEW)
# =====================================================
with tab4:
    st.header("🔄 Follow-up Sequences")
    st.caption(
        "Manage each record's follow-up sequence. Mark recipients as replied, "
        "pause/resume sequences, edit cadence, or reset progress."
    )

    if not all_records:
        st.info("No records yet. Upload an Excel file in Tab 1 first.")
    else:
        # ---- Filter bar ----
        fcol1, fcol2 = st.columns([1, 2])
        with fcol1:
            status_filter = st.selectbox(
                "Filter by status",
                options=["All", "active", "paused", "completed", "replied"],
                key="seq_status_filter",
            )
        with fcol2:
            search = st.text_input(
                "Search by email or business",
                key="seq_search",
                placeholder="Type to filter…",
            )

        filtered_records = all_records
        if status_filter != "All":
            filtered_records = [r for r in filtered_records
                                if r.get("sequence_status") == status_filter]
        if search:
            s = search.lower().strip()
            filtered_records = [
                r for r in filtered_records
                if s in r["email"].lower() or s in r["business_name"].lower()
            ]

        st.caption(f"Showing {len(filtered_records)} of {len(all_records)} record(s)")

        # ---- Compact summary table ----
        if filtered_records:
            summary_rows = []
            for r in filtered_records:
                done = int(r.get("followups_sent_count") or 0)
                cap  = int(r.get("max_followups") or DEFAULT_MAX_FOLLOWUPS)
                summary_rows.append({
                    "ID":             r["id"],
                    "Email":          r["email"],
                    "Business":       r["business_name"],
                    "Status":         r.get("sequence_status", "active"),
                    "Follow-ups":     f"{done} / {cap}",
                    "Every (days)":   r["followup_days"],
                    "Last sent":      (r.get("last_followup_sent_at")
                                       or r.get("last_email_sent_at") or "—")[:10],
                })
            st.dataframe(summary_rows, use_container_width=True, hide_index=True)

        st.divider()

        # ---- Per-record actions ----
        st.subheader("⚙️ Manage a record")
        record_labels = [f"#{r['id']} — {r['email']} ({r.get('sequence_status', 'active')})"
                         for r in filtered_records]
        label_to_id   = {f"#{r['id']} — {r['email']} ({r.get('sequence_status', 'active')})": r["id"]
                         for r in filtered_records}

        if not record_labels:
            st.info("No records match the current filter.")
        else:
            picked_label = st.selectbox(
                "Select a record",
                options=record_labels,
                key="seq_pick_record",
            )
            picked_id = label_to_id[picked_label]
            record    = get_record_by_id(picked_id)

            # ---- Details ----
            d1, d2, d3, d4 = st.columns(4)
            d1.metric("Status", record.get("sequence_status", "active"))
            d2.metric(
                "Follow-ups sent",
                f"{record.get('followups_sent_count', 0)} / {record.get('max_followups', DEFAULT_MAX_FOLLOWUPS)}",
            )
            d3.metric("Cadence (days)", record["followup_days"])
            d4.metric("Replied?", "Yes" if record.get("replied") else "No")

            st.text(f"Person:        {record['person_name']}")
            st.text(f"Business:      {record['business_name']}")
            st.text(f"Website:       {record.get('website_url', '')}")
            st.text(f"Email:         {record['email']}")
            st.text(f"First sent:    {record.get('last_email_sent_at') or '—'}")
            st.text(f"Last follow-up: {record.get('last_followup_sent_at') or '—'}")

            st.divider()

            # ---- Edit cadence / max ----
            st.markdown("**✏️ Edit cadence**")
            e1, e2, e3 = st.columns([1, 1, 1])
            with e1:
                new_days = st.number_input(
                    "Days between follow-ups",
                    min_value=1, max_value=365,
                    value=int(record["followup_days"]),
                    key=f"edit_days_{picked_id}",
                )
            with e2:
                new_max = st.number_input(
                    "Max follow-ups",
                    min_value=1, max_value=15,
                    value=int(record.get("max_followups", DEFAULT_MAX_FOLLOWUPS)),
                    key=f"edit_max_{picked_id}",
                )
            with e3:
                st.write("")
                st.write("")
                if st.button("💾 Save changes", key=f"save_seq_{picked_id}",
                             use_container_width=True):
                    update_record_followup_settings(
                        picked_id,
                        followup_days=int(new_days),
                        max_followups=int(new_max),
                    )
                    st.success("✅ Updated.")
                    st.rerun()

            st.divider()

            # ---- Status actions ----
            st.markdown("**🎛️ Sequence controls**")
            a1, a2, a3, a4, a5 = st.columns(5)
            current_status = record.get("sequence_status", "active")

            with a1:
                if st.button(
                    "💬 Mark Replied",
                    key=f"mark_replied_{picked_id}",
                    use_container_width=True,
                    disabled=current_status == "replied",
                    help="Stop the sequence — recipient responded",
                ):
                    set_record_status(picked_id, "replied")
                    st.success("✅ Marked as replied. Sequence stopped.")
                    st.rerun()
            with a2:
                if st.button(
                    "⏸ Pause",
                    key=f"pause_{picked_id}",
                    use_container_width=True,
                    disabled=current_status != "active",
                ):
                    set_record_status(picked_id, "paused")
                    st.success("⏸ Sequence paused.")
                    st.rerun()
            with a3:
                if st.button(
                    "▶ Resume",
                    key=f"resume_{picked_id}",
                    use_container_width=True,
                    disabled=current_status not in ("paused", "replied", "completed"),
                ):
                    set_record_status(picked_id, "active")
                    st.success("▶ Sequence resumed.")
                    st.rerun()
            with a4:
                if st.button(
                    "🔁 Reset",
                    key=f"reset_{picked_id}",
                    use_container_width=True,
                    help="Reset progress to zero (sends first email again next run)",
                ):
                    reset_record_sequence(picked_id)
                    st.success("🔁 Sequence reset to start.")
                    st.rerun()
            with a5:
                confirm_del = st.checkbox(
                    "Confirm delete",
                    key=f"confirm_del_record_{picked_id}",
                )
                if st.button(
                    "🗑️ Delete",
                    key=f"del_record_{picked_id}",
                    type="primary",
                    use_container_width=True,
                    disabled=not confirm_del,
                ):
                    delete_record(picked_id)
                    st.success("✅ Record deleted.")
                    st.rerun()


# =====================================================
# TAB 5 — Logs
# =====================================================
with tab5:
    st.header("📋 Email Logs")
    st.caption("Every email send attempt is recorded here.")

    logs = get_all_logs()
    if not logs:
        st.info("📭 No logs yet. Run a campaign in Tab 3 to start logging.")
    else:
        st.subheader("🔍 Filters")
        fcol1, fcol2, fcol3 = st.columns([1, 1, 2])
        with fcol1:
            filter_status = st.selectbox(
                "Status", options=["All", "sent", "failed"], key="filter_status"
            )
        with fcol2:
            filter_type = st.selectbox(
                "Email type", options=["All", "new", "followup"], key="filter_type"
            )
        with fcol3:
            st.metric("Total logs", len(logs))

        filtered = logs
        if filter_status != "All":
            filtered = [l for l in filtered if l["status"] == filter_status]
        if filter_type != "All":
            filtered = [l for l in filtered if l["email_type"] == filter_type]

        st.caption(f"Showing {len(filtered)} of {len(logs)} log(s)")

        if not filtered:
            st.info("No logs match the filters.")
        else:
            rows = []
            for log in filtered:
                badge = "✅ sent" if log["status"] == "sent" else "❌ failed"
                step = log.get("followup_step", 0)
                step_text = f"#{step}" if step else "—"
                rows.append({
                    "Timestamp": log["timestamp"][:19].replace("T", " "),
                    "Email":     log["email"],
                    "Template":  f"#{log['template_number']}",
                    "Type":      log["email_type"],
                    "Step":      step_text,
                    "Status":    badge,
                    "Error":     log["error_message"] or "—",
                })
            st.dataframe(rows, use_container_width=True, hide_index=True)

        st.divider()
        st.subheader("🔁 Retry Failed Emails")

        failed_logs = get_failed_logs()
        st.caption(f"There are currently **{len(failed_logs)}** failed log(s).")

        if failed_logs:
            if st.button("🔁 Retry All Failed", type="primary", key="retry_btn"):
                records_by_email = {r["email"]: r for r in get_all_records()}
                retry_progress = st.progress(0, text="Retrying...")
                retry_status   = st.empty()
                retry_success  = 0
                retry_failed   = 0

                for idx, failed_log in enumerate(failed_logs, start=1):
                    pct = idx / len(failed_logs)
                    retry_progress.progress(pct,
                        text=f"Retrying {idx} of {len(failed_logs)}...")

                    record = records_by_email.get(failed_log["email"])
                    step   = failed_log.get("followup_step", 0)

                    if record is None:
                        log_email_attempt(
                            email=failed_log["email"],
                            template_number=failed_log["template_number"],
                            email_type=failed_log["email_type"],
                            status="failed",
                            error_message="Original record no longer exists in database",
                            followup_step=step,
                        )
                        retry_failed += 1
                        continue

                    email_type = failed_log["email_type"]
                    match_result = match_template(record, email_type)
                    if not match_result["success"]:
                        log_email_attempt(
                            email=failed_log["email"],
                            template_number=failed_log["template_number"],
                            email_type=email_type,
                            status="failed",
                            error_message=match_result["error"],
                            followup_step=step,
                        )
                        retry_failed += 1
                        continue

                    merged = match_result["data"]
                    merged["followup_step"] = step

                    try:
                        built = build_email(merged)
                    except Exception as e:
                        log_email_attempt(
                            email=failed_log["email"],
                            template_number=merged["template_number"],
                            email_type=email_type,
                            status="failed",
                            error_message=f"Render error: {e}",
                            followup_step=step,
                        )
                        retry_failed += 1
                        continue

                    send_result = send_email(
                        to_email=failed_log["email"],
                        subject=built["final_subject"],
                        body=built["final_body"],
                    )

                    if send_result["success"]:
                        log_email_attempt(
                            email=failed_log["email"],
                            template_number=merged["template_number"],
                            email_type=email_type,
                            status="sent",
                            error_message=None,
                            followup_step=step,
                        )
                        retry_success += 1
                    else:
                        log_email_attempt(
                            email=failed_log["email"],
                            template_number=merged["template_number"],
                            email_type=email_type,
                            status="failed",
                            error_message=send_result["error"],
                            followup_step=step,
                        )
                        retry_failed += 1

                retry_progress.progress(1.0, text="Done!")
                if retry_success > 0:
                    retry_status.success(
                        f"✅ Retry complete: {retry_success} succeeded, {retry_failed} still failed"
                    )
                else:
                    retry_status.warning(
                        f"⚠️ Retry complete: 0 succeeded, {retry_failed} still failed"
                    )
                st.rerun()
        else:
            st.success("🎉 No failed logs to retry!")

        st.divider()
        with st.expander("⚠️ Danger zone — clear all logs"):
            confirm_logs = st.checkbox(
                "Yes, I understand this will permanently delete all log entries.",
                key="confirm_delete_all_logs",
            )
            if st.button(
                "🔥 Delete ALL logs",
                disabled=not confirm_logs,
                key="delete_all_logs_btn",
            ):
                n = delete_all_logs()
                st.success(f"✅ Deleted {n} log(s).")
                st.rerun()


# =====================================================
# TAB 6 — How It Works
# =====================================================
with tab6:
    st.header("📖 How It Works")
    st.caption("Technical documentation for the Email Automation System (v2).")

    st.subheader("1. Project Overview")
    st.write(
        "Manual-trigger email automation built on Python + Streamlit. "
        "Pipeline of 7 fixed nodes (n8n-style). Recipients are uploaded as Excel, "
        "templates as Word docs, and the daily campaign sends the first email then "
        "up to 15 automatic follow-ups using a single follow-up template, with a "
        "user-configurable delay between each."
    )

    st.divider()
    st.subheader("2. The Follow-up System (v2)")
    st.markdown(
        "- **One follow-up template** is reused for every follow-up.\n"
        "- A follow-up is sent every `followup_days` days after the last email "
        "(first email *or* most recent follow-up).\n"
        "- The sequence stops automatically once `followups_sent_count` reaches "
        "`max_followups` (defaults to **15**, hard cap **15**).\n"
        "- Each record has a **`sequence_status`**:\n"
        "  - `active` — pipeline will send the next due email.\n"
        "  - `paused` — pipeline skips this record until resumed.\n"
        "  - `replied` — user manually marked the recipient as having replied. Stops the sequence.\n"
        "  - `completed` — cap reached, no more follow-ups will be sent.\n"
        "- The Jinja2 variable `{{ followup_step }}` is available inside templates "
        "(0 for the first email, 1..N for follow-ups), so you can write things like "
        "`Following up (#{{ followup_step }})` in your subject."
    )

    st.divider()
    st.subheader("3. Schema Changes vs v1")
    st.code(
        "records.website_url            TEXT  (new, required)\n"
        "records.followups_sent_count   INT   (replaces binary followup_sent)\n"
        "records.max_followups          INT   (default 15)\n"
        "records.last_followup_sent_at  TEXT  (separate from first-email timestamp)\n"
        "records.replied                INT   (0/1 manual flag)\n"
        "records.sequence_status        TEXT  (active|paused|completed|replied)\n"
        "logs.followup_step             INT   (which follow-up iteration: 0..15)",
        language=None,
    )
    st.info(
        "🔁 Migrations are applied automatically on startup. Legacy DBs are upgraded in place — "
        "no data loss."
    )

    st.divider()
    st.subheader("4. Dashboard Tabs")
    st.markdown(
        "- **📥 Upload Data** — upload Excel, preview, save. Delete individual / bulk / all records.\n"
        "- **📄 Upload Templates** — upload Word, preview, save. Delete individual / bulk / all templates.\n"
        "- **🚀 Run Campaign** — preview the day's queue or run the daily campaign now.\n"
        "- **🔄 Follow-ups** — per-record sequence management: mark replied, pause/resume, "
        "reset, edit cadence, delete.\n"
        "- **📋 Logs** — filterable send log, retry failed, clear all logs."
    )

    st.divider()
    st.subheader("5. Daily Campaign Decision Tree")
    st.code(
        "for each record:\n"
        "    if status in {paused, replied, completed}: SKIP\n"
        "    elif last_email_sent_at is NULL: SEND first email\n"
        "    elif followups_sent_count >= max_followups: SKIP (auto-complete)\n"
        "    else:\n"
        "        anchor = last_followup_sent_at or last_email_sent_at\n"
        "        if today >= anchor + followup_days:\n"
        "            SEND follow-up #(count+1)\n"
        "            count += 1\n"
        "        else:\n"
        "            SKIP (not due yet)",
        language="python",
    )

    st.divider()
    st.subheader("6. Security")
    st.markdown(
        "- SMTP credentials live in `.env` (gitignored), never hardcoded.\n"
        "- Email + URL formats validated before any DB write.\n"
        "- All pipeline exceptions are caught and logged — never crashes mid-run.\n"
        "- Destructive UI actions (delete all records/templates/logs) require explicit confirmation."
    )

    st.divider()
    st.subheader("7. Project Structure")
    st.code(
        "email_automation/\n"
        "├── app.py                       (Streamlit entry — 6 tabs)\n"
        "├── pipeline.py                  (Daily campaign + 15-step follow-up logic)\n"
        "├── nodes/\n"
        "│   ├── excel_reader.py         (Node 1 — adds website_url)\n"
        "│   ├── template_loader.py      (Node 2)\n"
        "│   ├── db_store.py             (Node 3 — schema + delete helpers + migrations)\n"
        "│   ├── matcher.py              (Node 4 — passes website_url through)\n"
        "│   ├── email_builder.py        (Node 5 — Jinja2 + followup_step)\n"
        "│   ├── email_sender.py         (Node 6)\n"
        "│   └── logger_node.py          (Node 7 — records followup_step)\n"
        "├── uploads/                    (sample + uploaded Excel files)\n"
        "├── templates_uploads/          (sample + uploaded Word templates)\n"
        "├── database/                   (SQLite — auto-created)\n"
        "├── .env / .env.example / .gitignore / requirements.txt",
        language=None,
    )

    st.divider()
    st.caption("— End of Documentation —")
