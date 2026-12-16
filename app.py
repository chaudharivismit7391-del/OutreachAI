import json
import re
import uuid
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
import core


# ==========================================
# PAGE CONFIGURATION
# ==========================================

st.set_page_config(
    page_title="OutreachAI",
    page_icon="✉️",
    layout="centered"
)

# Handle Google's redirect back to this hosted Streamlit page.
if "code" in st.query_params and "state" in st.query_params:
    try:
        connected_address = core.complete_gmail_login(
            st.query_params["code"], st.query_params["state"]
        )
        st.query_params.clear()
        st.success(f"Gmail connected: {connected_address}")
        st.rerun()
    except Exception as oauth_error:
        st.query_params.clear()
        st.error(f"Google Gmail login failed: {oauth_error}")


# ==========================================
# PREMIUM UI DESIGN
# ==========================================

st.markdown("""
<style>
.stApp {
    background: radial-gradient(
        circle at top right,
        #242044 0%,
        #10111D 38%,
        #0B0D16 100%
    );
    color: #F8FAFC;
}

[data-testid="stHeader"] {
    background: transparent;
}

.block-container {
    max-width: 1150px;
    padding-top: 2rem;
    padding-bottom: 3rem;
}

h1, h2, h3 {
    color: #F8FAFC !important;
    font-weight: 750 !important;
    letter-spacing: -0.7px;
}

p, label {
    color: #CBD5E1;
}

.stButton > button {
    background: linear-gradient(135deg, #8B5CF6, #6366F1);
    color: white !important;
    border: none;
    border-radius: 12px;
    padding: 0.75rem 1.5rem;
    font-weight: 700;
    min-height: 48px;
    transition: all 0.25s ease;
    box-shadow: 0 5px 22px rgba(99,102,241,0.25);
}

.stButton > button:hover {
    transform: translateY(-2px);
    box-shadow: 0 8px 28px rgba(139,92,246,0.4);
}

[data-testid="stFileUploader"] {
    background: rgba(139,92,246,0.08);
    border: 1.5px dashed #8B5CF6;
    border-radius: 18px;
    padding: 18px;
}

[data-testid="stVerticalBlockBorderWrapper"] {
    background: rgba(255,255,255,0.035);
    border: 1px solid rgba(167,139,250,0.16);
    border-radius: 18px;
}

.stTextInput input,
.stTextArea textarea,
.stNumberInput input {
    background: #171A2B !important;
    color: white !important;
    border: 1px solid #343650 !important;
    border-radius: 10px !important;
}

.stSelectbox div[data-baseweb="select"] > div {
    background: #171A2B;
    border-color: #343650;
    border-radius: 10px;
}

.stProgress > div > div > div {
    background: linear-gradient(90deg, #8B5CF6, #22D3EE);
}

[data-testid="stMetric"] {
    background: rgba(139,92,246,0.08);
    border: 1px solid rgba(139,92,246,0.2);
    padding: 18px;
    border-radius: 15px;
}

[data-testid="stDataFrame"] {
    border: 1px solid #343650;
    border-radius: 12px;
}

[data-testid="stAlert"] {
    border-radius: 12px;
}

hr {
    border-color: rgba(255,255,255,0.10);
}

[data-testid="stSidebar"] {
    background: #101221;
    border-right: 1px solid #292D43;
}
</style>
""", unsafe_allow_html=True)


# ==========================================
# HERO SECTION - HTML COMPONENT
# ==========================================

components.html("""
<!DOCTYPE html>
<html>
<head>
<style>
    * {
        box-sizing: border-box;
    }

    body {
        margin: 0;
        padding: 15px 5px;
        background: transparent;
        font-family: Arial, sans-serif;
        text-align: center;
    }

    .badge {
        display: inline-block;
        padding: 9px 20px;
        border: 1px solid rgba(167,139,250,0.4);
        border-radius: 30px;
        background: rgba(139,92,246,0.12);
        color: #C4B5FD;
        font-size: 12px;
        font-weight: bold;
        letter-spacing: 2px;
        margin-bottom: 25px;
    }

    h1 {
        font-size: 43px;
        font-weight: 850;
        line-height: 1.2;
        letter-spacing: -1.5px;
        background: linear-gradient(
            90deg,
            #FFFFFF,
            #C4B5FD,
            #67E8F9
        );
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        margin: 0;
    }

    p {
        color: #A5B4CF;
        font-size: 15px;
        line-height: 1.8;
        margin-top: 18px;
    }

    @media(max-width:600px) {
        h1 {
            font-size: 30px;
        }
    }
</style>
</head>

<body>
    <div class="badge">✦ OUTREACHAI STUDIO</div>

    <h1>Make every first impression count.</h1>

    <p>
        Research companies. Create personalized emails.<br>
        Deliver them straight to Gmail.
    </p>
</body>
</html>
""", height=245, scrolling=False)

st.caption(
    "Your AI-powered outreach workspace · Review every email before sending."
)


# ==========================================
# ONE-TIME SETUP & GMAIL CONNECTION
# ==========================================

with st.expander("⚙️ One-time setup & Gmail connection", expanded=False):

    st.write("Your OutreachAI settings are managed in your hosted workspace.")

    provider = st.selectbox(
        "AI provider",
        ["gemini", "openai"],
        index=0 if core.setting("provider", "gemini") == "gemini" else 1,
        format_func=lambda x: "Google Gemini" if x == "gemini" else "OpenAI"
    )

    gemini_key = st.text_input(
        "Gemini API key",
        value=core.setting("gemini_api_key", ""),
        type="password"
    )

    openai_key = st.text_input(
        "OpenAI API key",
        value=core.setting("openai_api_key", ""),
        type="password"
    )

    cc = st.text_input(
        "CC recipients (comma separated)",
        value=core.setting(
            "default_cc",
            
        )
    )

    signature = st.text_area(
        "Email signature",
        value=core.setting("default_signature", ""),
        height=145
    )

    profile = st.file_uploader(
        "Company profile PDF (attached to every new draft)",
        type=["pdf"],
        key="profile_pdf"
    )

    if st.button("Save setup", type="primary", use_container_width=True):

        core.save_setting("provider", provider)
        core.save_setting("gemini_api_key", gemini_key)
        core.save_setting("openai_api_key", openai_key)
        core.save_setting("default_cc", cc)
        core.save_setting("default_signature", signature)

        if profile is not None:

            for old in core.attachments(None):
                if (
                    old["campaign_id"] is None
                    and old["filename"].lower().endswith(".pdf")
                ):
                    Path(old["path"]).unlink(missing_ok=True)

            with core.db() as conn:
                conn.execute(
                    """
                    DELETE FROM attachments
                    WHERE campaign_id IS NULL
                    AND lower(filename) LIKE '%.pdf'
                    """
                )

            core.add_attachment(profile, None)

        st.success("Setup saved locally.")

    st.divider()

    a, b = st.columns(2)

    with a:
        if core.gmail_is_connected():
            st.success(f"Gmail connected: {core.setting('connected_gmail', '')}")
        else:
            st.info("Gmail is not connected in this browser session.")

        if st.button("Connect Gmail", use_container_width=True):
                   try:
            auth_url = core.gmail_login_url()

            st.link_button(
                "Reconnect Gmail" if core.gmail_is_connected() else "Connect Gmail",
                auth_url,
                use_container_width=True,
            )

        except Exception as exc:
            st.error(f"Could not start Google login: {exc}")
    with b:
        st.markdown("""
        **Google login**

        1. Click **Connect Gmail**.
        2. Choose your Testriq Google account.
        3. Review and allow Gmail access.
        4. Return to OutreachAI.
        """)


# ==========================================
# SPREADSHEET UPLOAD
# ==========================================

st.divider()

st.markdown("## 1. Upload your prospect spreadsheet")

st.write(
    "Upload your Excel or CSV file. Company and Email columns are required. "
    "Website, contact, title, industry and notes improve personalization."
)

uploaded = st.file_uploader(
    "Choose Excel or CSV file",
    type=["xlsx", "xls", "csv"],
    key="prospects_file"
)


# ==========================================
# COLUMN MAPPING
# ==========================================

ALIASES = {
    "company": [
        "company",
        "company name",
        "organization",
        "organisation",
        "business"
    ],
    "email": [
        "email",
        "email address",
        "work email",
        "contact email"
    ],
    "website": [
        "website",
        "company website",
        "domain",
        "url",
        "company url"
    ],
    "contact": [
        "contact",
        "contact name",
        "name",
        "person",
        "first name"
    ],
    "title": [
        "title",
        "job title",
        "designation",
        "role",
        "position"
    ],
    "industry": [
        "industry",
        "sector",
        "business sector"
    ],
    "notes": [
        "notes",
        "description",
        "company description",
        "additional info"
    ]
}


def read_prospects(file):

    df = (
        pd.read_csv(file)
        if file.name.lower().endswith(".csv")
        else pd.read_excel(file)
    )

    df.columns = [
        str(c).strip().lower().replace("_", " ")
        for c in df.columns
    ]

    mapping = {}

    for target, aliases in ALIASES.items():

        found = next(
            (x for x in aliases if x in df.columns),
            None
        )

        if found:
            mapping[target] = found

    if "company" not in mapping or "email" not in mapping:
        raise ValueError(
            "Your spreadsheet must include Company and Email columns."
        )

    out = pd.DataFrame({
        target: df[source]
        for target, source in mapping.items()
    })

    for col in ["website", "contact", "title", "industry", "notes"]:
        if col not in out:
            out[col] = ""

    out = out.fillna("")

    out["company"] = out["company"].astype(str).str.strip()

    out["email"] = (
        out["email"]
        .astype(str)
        .str.strip()
        .str.lower()
    )

    out = out[
        (out.company != "")
        & (out.email != "")
    ]

    return (
        out.drop_duplicates(subset=["email"], keep="first")
        .reset_index(drop=True)
    )


# ==========================================
# READ UPLOADED PROSPECTS
# ==========================================

prospects = None

if uploaded is not None:

    try:

        prospects = read_prospects(uploaded)

        st.success(
            f"Found {len(prospects)} unique prospect(s) in this spreadsheet."
        )

        st.dataframe(
            prospects[["company", "contact", "email", "website"]].head(10),
            use_container_width=True,
            hide_index=True
        )

        if len(prospects) > 10:
            st.caption(f"Showing first 10 of {len(prospects)} rows.")

    except Exception as exc:
        st.error(str(exc))


# ==========================================
# AI RESEARCH & EMAIL DRAFT CREATION
# ==========================================

st.divider()

st.markdown("## 2. Research companies & create Gmail drafts")

st.write(
    "Each prospect is researched individually. "
    "The AI uses company-specific findings to write a distinct email. "
    "Your saved Company PDF profile is attached to each draft."
)

provider_now = core.setting("provider", "gemini")

ai_ready = bool(
    core.setting("gemini_api_key")
    if provider_now == "gemini"
    else core.setting("openai_api_key")
)

gmail_ready = core.gmail_is_connected()

x1, x2, x3 = st.columns(3)

x1.metric(
    "Prospects",
    len(prospects) if prospects is not None else 0
)

x2.metric(
    "AI setup",
    "Ready" if ai_ready else "Required"
)

x3.metric(
    "Gmail",
    "Connected" if gmail_ready else "Not connected"
)

if not ai_ready:
    st.warning(
        "Open One-time setup and save the selected AI provider's API key."
    )

if uploaded is None:

    st.info("Upload your Excel sheet to begin.")

elif prospects is not None and len(prospects) == 0:

    st.warning("No usable rows found.")

else:

    start = st.button(
        "🚀 Research companies & create all Gmail drafts",
        type="primary",
        use_container_width=True,
        disabled=(
            prospects is None
            or len(prospects) == 0
            or not ai_ready
        )
    )

    if start:

        try:

            gmail_address = core.gmail_profile()
            core.save_setting("connected_gmail", gmail_address)

            campaign_id = core.create_campaign(
                f"Excel outreach {uuid.uuid4().hex[:8]}",
                "Draft only",
                25,
                9,
                17,
                core.setting("followup_days", "3,7"),
                int(core.setting("max_followups", "2")),
                core.setting("default_cc", ""),
                core.setting("default_signature", ""),
                "Write concise, professional, conversational, highly personalized emails based on verified company research."
            )

            total = len(prospects)

            progress = st.progress(0)
            status = st.empty()
            summary = st.empty()

            made = 0
            skipped = 0
            errors = []

            shared_attachments = [
                x["path"]
                for x in core.attachments(campaign_id)
                if Path(x["path"]).exists()
            ]

            if not any(
                Path(p).suffix.lower() == ".pdf"
                for p in shared_attachments
            ):
                st.warning(
                    "No Company PDF profile is saved. "
                    "Drafts will be created without that attachment."
                )

            for i, row in prospects.iterrows():

                data = row.to_dict()

                email = str(
                    data.get("email", "")
                ).strip().lower()

                if not re.match(
                    r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
                    email
                ):
                    skipped += 1
                    progress.progress((i + 1) / total)
                    continue

                ok, message = core.add_lead(data, campaign_id)

                if not ok:

                    skipped += 1

                    errors.append(
                        f"{data['company']} ({email}): {message}"
                    )

                    progress.progress((i + 1) / total)
                    continue

                lead = next(
                    dict(x)
                    for x in core.leads(campaign_id)
                    if x["email"] == email
                )

                try:

                    status.info(
                        f"{i+1}/{total} · Researching {data['company']}…"
                    )

                    research, sources = core.ai_research(lead)

                    core.update_lead(
                        lead["id"],
                        research=research,
                        research_sources=json.dumps(sources),
                        status="Researched"
                    )

                    lead["research"] = research

                    status.info(
                        f"{i+1}/{total} · Writing personalized email for {data['company']}…"
                    )

                    subject, body = core.ai_write(
                        lead,
                        "Professional, concise, conversational and specific. Avoid generic claims.",
                        core.setting("default_signature", "")
                    )

                    core.update_lead(
                        lead["id"],
                        subject=subject,
                        body=body,
                        status="Email ready"
                    )

                    lead["subject"] = subject
                    lead["body"] = body

                    status.info(
                        f"{i+1}/{total} · Creating Gmail draft for {data['company']}…"
                    )

                    draft_id, thread_id = core.gmail_create_draft(
                        lead,
                        core.setting("default_cc", ""),
                        shared_attachments
                    )

                    core.update_lead(
                        lead["id"],
                        gmail_draft_id=draft_id,
                        gmail_thread_id=thread_id,
                        status="Drafted"
                    )

                    core.log(
                        "Gmail draft created",
                        f"{data['company']} <{email}>",
                        lead["id"],
                        campaign_id
                    )

                    made += 1

                except Exception as exc:

                    core.update_lead(
                        lead["id"],
                        status="Error"
                    )

                    core.log(
                        "Processing error",
                        f"{data['company']}: {exc}",
                        lead["id"],
                        campaign_id
                    )

                    errors.append(
                        f"{data['company']}: {exc}"
                    )

                progress.progress((i + 1) / total)

                summary.write(
                    f"**Drafts created: {made}/{total}** "
                    f"· Skipped: {skipped} "
                    f"· Errors: {len(errors)}"
                )

            status.success("Processing finished.")

            st.success(
                f"Created {made} Gmail draft(s) in {gmail_address}."
            )

            if skipped:
                st.warning(
                    f"Skipped {skipped} invalid, duplicate or suppressed prospect(s)."
                )

            if errors:

                with st.expander(f"View {len(errors)} issue(s)"):

                    for item in errors:
                        st.write("• " + item)

            st.info(
                "Review your messages in Gmail → Drafts. Nothing has been sent."
            )

        except Exception as exc:

            st.error(
                f"Could not start automation: {exc}"
            )


# ==========================================
# REVIEW & SEND
# ==========================================

st.divider()

st.markdown("## 3. Review & send")

st.write(
    "Send only the drafts you have reviewed. "
    "Use Gmail Drafts to make any edits before returning here."
)

campaign_rows = [
    dict(x)
    for x in core.campaigns()
]

if not campaign_rows:

    st.info(
        "Your created campaigns and drafts will appear here."
    )

else:

    campaign_options = {
        f"{c['name']} · {c['created_at'][:16]}": c["id"]
        for c in campaign_rows
    }

    chosen_label = st.selectbox(
        "Choose an outreach batch",
        list(campaign_options.keys())
    )

    chosen_campaign = campaign_options[chosen_label]

    batch_leads = [
        dict(x)
        for x in core.leads(chosen_campaign)
    ]

    pending = [
        x for x in batch_leads
        if x["status"] == "Drafted" and x["gmail_draft_id"]
    ]

    sent = [
        x for x in batch_leads
        if x["status"] == "Sent"
    ]

    failed = [
        x for x in batch_leads
        if x["status"] == "Send error"
    ]

    m1, m2, m3 = st.columns(3)

    m1.metric("Ready to send", len(pending))
    m2.metric("Already sent", len(sent))
    m3.metric("Send errors", len(failed))

    if pending:

        st.dataframe(
            pd.DataFrame([
                {
                    "Company": x["company"],
                    "Recipient": x["email"],
                    "Subject": x["subject"],
                    "Status": x["status"]
                }
                for x in pending
            ]),
            use_container_width=True,
            hide_index=True
        )

        st.warning(
            "Before continuing, review these messages in Gmail → Drafts. "
            "Any edits you make in Gmail will be included when the draft is sent."
        )

        confirm = st.checkbox(
            f"I have reviewed the {len(pending)} drafts and want to send all of them.",
            key=f"confirm_{chosen_campaign}"
        )

        if st.button(
            f"📨 Send All {len(pending)} reviewed drafts",
            type="primary",
            use_container_width=True,
            disabled=not confirm,
            key=f"sendall_{chosen_campaign}"
        ):

            try:

                core.gmail_profile()

                bar = st.progress(0)
                status = st.empty()

                succeeded = 0
                send_errors = []

                for idx, lead in enumerate(pending):

                    status.info(
                        f"Sending {idx+1}/{len(pending)} · "
                        f"{lead['company']} ({lead['email']})"
                    )

                    try:

                        message_id, thread_id = core.gmail_send_draft(
                            lead["gmail_draft_id"]
                        )

                        core.update_lead(
                            lead["id"],
                            status="Sent",
                            sent_at=core.now().isoformat(),
                            gmail_message_id=message_id,
                            gmail_thread_id=thread_id
                        )

                        core.log(
                            "Email sent with Send All",
                            f"{lead['company']} <{lead['email']}>",
                            lead["id"],
                            chosen_campaign
                        )

                        succeeded += 1

                    except Exception as exc:

                        core.update_lead(
                            lead["id"],
                            status="Send error"
                        )

                        core.log(
                            "Send error",
                            f"{lead['company']}: {exc}",
                            lead["id"],
                            chosen_campaign
                        )

                        send_errors.append(
                            f"{lead['company']} ({lead['email']}): {exc}"
                        )

                    bar.progress(
                        (idx + 1) / len(pending)
                    )

                status.success("Send All process finished.")

                st.success(
                    f"Successfully sent {succeeded} of {len(pending)} emails."
                )

                if send_errors:

                    with st.expander(
                        f"View {len(send_errors)} send error(s)"
                    ):

                        for item in send_errors:
                            st.write("• " + item)

                st.rerun()

            except Exception as exc:

                st.error(
                    f"Could not start sending: {exc}"
                )

    else:

        st.info(
            "There are no unsent drafts in this batch."
        )

    with st.expander("View all prospects in this batch"):

        st.dataframe(
            pd.DataFrame([
                {
                    "Company": x["company"],
                    "Email": x["email"],
                    "Status": x["status"],
                    "Subject": x["subject"]
                }
                for x in batch_leads
            ]),
            use_container_width=True,
            hide_index=True
        )


# ==========================================
# FOOTER
# ==========================================

st.divider()

st.caption(
    "✦ OutreachAI · Local-only · No automatic sending · "
    "Send All requires your confirmation · "
    "Duplicate protection is applied across campaigns."
)
