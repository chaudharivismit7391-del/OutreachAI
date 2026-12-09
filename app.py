import json, re, uuid
from pathlib import Path
import pandas as pd
import streamlit as st
import core

st.set_page_config(page_title="OutreachAI", page_icon="✉️", layout="centered")
st.markdown("""
<style>
.block-container{max-width:900px;padding-top:2rem;padding-bottom:3rem}
[data-testid="stFileUploader"]{border:1px dashed #888;border-radius:14px;padding:12px}
div.stButton>button{border-radius:10px;font-weight:650;min-height:2.7rem}
div[data-testid="stMetric"]{background:rgba(128,128,128,.07);padding:14px;border-radius:12px}
</style>
""", unsafe_allow_html=True)

st.markdown("# ✉️ OutreachAI")
st.caption("Upload your prospect spreadsheet. AI researches every company and creates personalized Gmail drafts.")

# One-time setup: API key, CC/signature, company profile and Gmail OAuth.
with st.expander("⚙️ One-time setup & Gmail connection", expanded=False):
    st.write("Configure once. Your keys and settings stay on this computer.")
    provider = st.selectbox("AI provider", ["gemini", "openai"], index=0 if core.setting("provider", "gemini") == "gemini" else 1,
                            format_func=lambda x: "Google Gemini" if x == "gemini" else "OpenAI")
    gemini_key = st.text_input("Gemini API key", value=core.setting("gemini_api_key", ""), type="password")
    openai_key = st.text_input("OpenAI API key", value=core.setting("openai_api_key", ""), type="password")
    cc = st.text_input("CC recipients (comma separated)", value=core.setting("default_cc", "atul.ahire@testriq.com, sana.dhamaskar@testriq.com"))
    signature = st.text_area("Email signature", value=core.setting("default_signature", ""), height=145)
    profile = st.file_uploader("Testriq company profile PDF (attached to every draft)", type=["pdf"], key="profile_pdf")
    if st.button("Save setup", type="primary", use_container_width=True):
        core.save_setting("provider", provider)
        core.save_setting("gemini_api_key", gemini_key)
        core.save_setting("openai_api_key", openai_key)
        core.save_setting("default_cc", cc)
        core.save_setting("default_signature", signature)
        if profile is not None:
            # Replace previous shared PDF attachments with the newly uploaded profile.
            for old in core.attachments(None):
                if old["filename"].lower().endswith(".pdf"):
                    Path(old["path"]).unlink(missing_ok=True)
            with core.db() as conn:
                conn.execute("DELETE FROM attachments WHERE campaign_id IS NULL AND lower(filename) LIKE '%.pdf'")
            core.add_attachment(profile, None)
        st.success("Setup saved locally.")
    st.divider()
    left, right = st.columns(2)
    with left:
        if (core.ROOT / "credentials.json").exists(): st.success("Google OAuth credentials file found")
        else: st.warning("credentials.json not found beside app.py")
        if (core.ROOT / "token.json").exists(): st.success("Gmail authorization token saved")
        else: st.info("Gmail not connected yet")
        if st.button("Connect / verify Gmail", use_container_width=True):
            try:
                address = core.gmail_profile()
                core.save_setting("connected_gmail", address)
                st.success(f"Connected Gmail: {address}")
            except Exception as exc: st.error(str(exc))
    with right:
        st.markdown("**One-time Google setup**\n\n1. Enable Gmail API in Google Cloud.\n2. Create OAuth Client ID → Desktop app.\n3. Download the JSON as `credentials.json`.\n4. Place it beside `app.py`.\n5. Click **Connect / verify Gmail**.")

st.divider()
st.markdown("## 1. Upload your Excel sheet")
st.write("Required columns: **Company** and **Email**. Website and contact details help AI personalize the email.")
uploaded = st.file_uploader("Choose Excel or CSV file", type=["xlsx", "xls", "csv"], key="prospects_file")

ALIASES = {
    "company": ["company", "company name", "organization", "organisation", "business"],
    "email": ["email", "email address", "work email", "contact email"],
    "website": ["website", "company website", "domain", "url", "company url"],
    "contact": ["contact", "contact name", "name", "person", "first name"],
    "title": ["title", "job title", "designation", "role", "position"],
    "industry": ["industry", "sector", "business sector"],
    "notes": ["notes", "description", "company description", "additional info"],
}

def read_prospects(file):
    df = pd.read_csv(file) if file.name.lower().endswith(".csv") else pd.read_excel(file)
    df.columns = [str(c).strip().lower().replace("_", " ") for c in df.columns]
    mapping = {}
    for target, aliases in ALIASES.items():
        found = next((x for x in aliases if x in df.columns), None)
        if found: mapping[target] = found
    if "company" not in mapping or "email" not in mapping:
        raise ValueError("Your spreadsheet must include Company and Email columns.")
    out = pd.DataFrame({target: df[source] for target, source in mapping.items()})
    for col in ["website", "contact", "title", "industry", "notes"]:
        if col not in out: out[col] = ""
    out = out.fillna("")
    out["company"] = out["company"].astype(str).str.strip()
    out["email"] = out["email"].astype(str).str.strip().str.lower()
    out = out[(out.company != "") & (out.email != "")]
    return out.drop_duplicates(subset=["email"], keep="first").reset_index(drop=True)

prospects = None
if uploaded is not None:
    try:
        prospects = read_prospects(uploaded)
        st.success(f"Found {len(prospects)} unique prospect(s).")
        st.dataframe(prospects[["company", "contact", "email", "website"]].head(8), use_container_width=True, hide_index=True)
        if len(prospects) > 8: st.caption(f"Showing first 8 of {len(prospects)} rows.")
    except Exception as exc: st.error(str(exc))

st.markdown("## 2. Create personalized Gmail drafts")
st.write("Click Start. OutreachAI researches each company, identifies a relevant testing angle, writes a unique email, and saves it in Gmail Drafts. **It never sends automatically.**")
if uploaded is None:
    st.info("Upload your Excel sheet to begin.")
elif prospects is not None and len(prospects) == 0:
    st.warning("No usable rows found. Check the Company and Email columns.")
else:
    provider_now = core.setting("provider", "gemini")
    ai_ready = bool(core.setting("gemini_api_key") if provider_now == "gemini" else core.setting("openai_api_key"))
    c1, c2, c3 = st.columns(3)
    c1.metric("Prospects", len(prospects) if prospects is not None else 0)
    c2.metric("AI setup", "Ready" if ai_ready else "Required")
    c3.metric("Gmail", "Token saved" if (core.ROOT / "token.json").exists() else "Connect once")
    if not ai_ready: st.warning("Open One-time setup and save your selected AI provider's API key.")
    start = st.button("🚀 Research companies & create all Gmail drafts", type="primary", use_container_width=True,
                      disabled=(prospects is None or len(prospects) == 0 or not ai_ready))
    if start:
        try:
            # Verify Gmail first so AI credits are not spent if OAuth is not ready.
            gmail_address = core.gmail_profile()
            core.save_setting("connected_gmail", gmail_address)
            campaign_id = core.create_campaign(
                f"Excel outreach {uuid.uuid4().hex[:8]}", "Draft only", 25, 9, 17,
                core.setting("followup_days", "3,7"), int(core.setting("max_followups", "2")),
                core.setting("default_cc", ""), core.setting("default_signature", ""),
                "Write concise, professional, conversational, highly personalized emails based on verified company research."
            )
            total = len(prospects)
            progress = st.progress(0)
            status = st.empty()
            summary = st.empty()
            made, skipped, errors = 0, 0, []
            for i, row in prospects.iterrows():
                data = row.to_dict()
                email = str(data.get("email", "")).strip().lower()
                if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
                    skipped += 1
                    progress.progress((i + 1) / total)
                    continue
                ok, message = core.add_lead(data, campaign_id)
                if not ok:
                    skipped += 1
                    errors.append(f"{data['company']}: {message}")
                    progress.progress((i + 1) / total)
                    continue
                lead = next(dict(x) for x in core.leads(campaign_id) if x["email"] == email)
                try:
                    status.info(f"{i+1}/{total} · Researching {data['company']}…")
                    research, sources = core.ai_research(lead)
                    core.update_lead(lead["id"], research=research, research_sources=json.dumps(sources), status="Researched")
                    lead["research"] = research
                    status.info(f"{i+1}/{total} · Writing personalized email for {data['company']}…")
                    subject, body = core.ai_write(lead, "Professional, concise, conversational and specific. Avoid generic claims.", core.setting("default_signature", ""))
                    core.update_lead(lead["id"], subject=subject, body=body, status="Email ready")
                    lead["subject"], lead["body"] = subject, body
                    status.info(f"{i+1}/{total} · Creating Gmail draft for {data['company']}…")
                    attachments = [x["path"] for x in core.attachments(campaign_id) if Path(x["path"]).exists()]
                    draft_id, thread_id = core.gmail_create_draft(lead, core.setting("default_cc", ""), attachments)
                    core.update_lead(lead["id"], gmail_draft_id=draft_id, gmail_thread_id=thread_id, status="Drafted")
                    core.log("Gmail draft created", f"{data['company']} <{email}>", lead["id"], campaign_id)
                    made += 1
                except Exception as exc:
                    core.update_lead(lead["id"], status="Error")
                    core.log("Processing error", f"{data['company']}: {exc}", lead["id"], campaign_id)
                    errors.append(f"{data['company']}: {exc}")
                progress.progress((i + 1) / total)
                summary.write(f"**Drafts created: {made}/{total}** · Skipped: {skipped} · Errors: {len(errors)}")
            status.success("Processing finished.")
            st.success(f"Created {made} Gmail draft(s) in {gmail_address}.")
            if skipped: st.warning(f"Skipped {skipped} invalid, duplicate or suppressed prospect(s).")
            if errors:
                with st.expander(f"View {len(errors)} issue(s)"):
                    for item in errors: st.write("• " + item)
            st.info("Open Gmail → Drafts to review your personalized emails. Nothing has been sent.")
        except Exception as exc:
            st.error(f"Could not start automation: {exc}")

st.divider()
st.caption("Local-only · Gmail drafts only · API keys and Gmail authorization remain on this computer.")
