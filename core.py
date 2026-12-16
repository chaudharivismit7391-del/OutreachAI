import os, json, sqlite3, uuid, base64, mimetypes, re
from pathlib import Path
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.utils import make_msgid
from dotenv import load_dotenv, set_key
import requests

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
ATTACHMENTS = DATA / "attachments"
DB_PATH = DATA / "outreachai.db"
ENV_PATH = ROOT / ".env"
DATA.mkdir(exist_ok=True)
ATTACHMENTS.mkdir(parents=True, exist_ok=True)
if not ENV_PATH.exists():
    ENV_PATH.write_text("", encoding="utf-8")
load_dotenv(ENV_PATH, override=True)

def now():
    return datetime.now().astimezone()

def db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS campaigns(
          id TEXT PRIMARY KEY, name TEXT NOT NULL, mode TEXT DEFAULT 'approval',
          status TEXT DEFAULT 'Draft', created_at TEXT, daily_cap INTEGER DEFAULT 25,
          start_hour INTEGER DEFAULT 9, end_hour INTEGER DEFAULT 17,
          followup_days TEXT DEFAULT '3,7', max_followups INTEGER DEFAULT 2,
          cc TEXT DEFAULT '', signature TEXT DEFAULT '', instructions TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS leads(
          id TEXT PRIMARY KEY, campaign_id TEXT, company TEXT NOT NULL,
          email TEXT NOT NULL, website TEXT DEFAULT '', contact TEXT DEFAULT '',
          title TEXT DEFAULT '', industry TEXT DEFAULT '', notes TEXT DEFAULT '',
          research TEXT DEFAULT '', research_sources TEXT DEFAULT '',
          subject TEXT DEFAULT '', body TEXT DEFAULT '', status TEXT DEFAULT 'Imported',
          gmail_draft_id TEXT DEFAULT '', gmail_message_id TEXT DEFAULT '',
          gmail_thread_id TEXT DEFAULT '', sent_at TEXT DEFAULT '',
          last_reply_check TEXT DEFAULT '', followup_count INTEGER DEFAULT 0,
          next_followup_at TEXT DEFAULT '', opted_out INTEGER DEFAULT 0,
          created_at TEXT, FOREIGN KEY(campaign_id) REFERENCES campaigns(id)
        );
        CREATE TABLE IF NOT EXISTS attachments(
          id TEXT PRIMARY KEY, campaign_id TEXT, filename TEXT, path TEXT,
          created_at TEXT, FOREIGN KEY(campaign_id) REFERENCES campaigns(id)
        );
        CREATE TABLE IF NOT EXISTS activity(
          id TEXT PRIMARY KEY, lead_id TEXT, campaign_id TEXT, event TEXT,
          detail TEXT, created_at TEXT
        );
        CREATE TABLE IF NOT EXISTS suppressions(
          email TEXT PRIMARY KEY, reason TEXT, created_at TEXT
        );
        CREATE TABLE IF NOT EXISTS followups(
          id TEXT PRIMARY KEY, lead_id TEXT, sequence_no INTEGER,
          due_at TEXT, status TEXT DEFAULT 'Scheduled', subject TEXT DEFAULT '',
          body TEXT DEFAULT '', gmail_draft_id TEXT DEFAULT '', created_at TEXT,
          FOREIGN KEY(lead_id) REFERENCES leads(id)
        );
        """)
        defaults = {
          "provider":"gemini", "gemini_model":"gemini-3.5-flash-lite",
          "openai_model":"gpt-4.1-mini", "sending_mode":"Approval required",
          "daily_cap":"25", "start_hour":"9", "end_hour":"17",
          "timezone":"Asia/Kolkata", "auto_send_enabled":"false",
          "research_depth":"deep",
          "default_cc":"atul.ahire@testriq.com, sana.dhamaskar@testriq.com",
          "default_signature":"Best regards,\nVismit Chaudhari\nBusiness Development Executive\n+91 7391933467\nvismit.chaudhari@testriq.com\nlinkedin.com/in/vismit-chaudhari-5b3171273?utm_source=share_via&utm_content=profile&utm_medium=member_android",
          "followup_days":"3,7", "max_followups":"2"
        }
        for k, v in defaults.items():
            c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, v))
        # Migrate the obsolete model only when that exact old value is stored.
        c.execute("""UPDATE settings SET value='gemini-3.5-flash-lite'
                     WHERE key='gemini_model'
                     AND value IN ('gemini-2.5-flash','models/gemini-2.5-flash')""")
        # Enforce draft-only follow-up processing even if an old database opted in.
        c.execute("""INSERT INTO settings(key,value) VALUES('auto_send_enabled','false')
                     ON CONFLICT(key) DO UPDATE SET value='false'""")

def setting(key, default=""):
    with db() as c:
        r = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r["value"] if r else default

def save_setting(key, value):
    with db() as c:
        c.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (key, str(value)))
    if key in ("gemini_api_key", "openai_api_key", "tavily_api_key"):
        envname = {"gemini_api_key":"GEMINI_API_KEY", "openai_api_key":"OPENAI_API_KEY",
                   "tavily_api_key":"TAVILY_API_KEY"}[key]
        set_key(str(ENV_PATH), envname, str(value))
        os.environ[envname] = str(value)

def log(event, detail="", lead_id=None, campaign_id=None):
    with db() as c:
        c.execute("INSERT INTO activity VALUES(?,?,?,?,?,?)",
                  (uuid.uuid4().hex, lead_id, campaign_id, event, detail, now().isoformat()))

def campaigns():
    with db() as c:
        return c.execute("SELECT * FROM campaigns ORDER BY created_at DESC").fetchall()

def create_campaign(name, mode, daily_cap, start_hour, end_hour, followup_days, max_followups, cc, signature, instructions):
    cid = uuid.uuid4().hex
    with db() as c:
        c.execute("""INSERT INTO campaigns(id,name,mode,status,created_at,daily_cap,start_hour,end_hour,followup_days,max_followups,cc,signature,instructions)
        VALUES(?,?,?,'Draft',?,?,?,?,?,?,?,?,?)""",
        (cid, name, mode, now().isoformat(), daily_cap, start_hour, end_hour, followup_days, max_followups, cc, signature, instructions))
    log("Campaign created", name, campaign_id=cid)
    return cid

def update_campaign(cid, **fields):
    allowed = {"name","mode","status","daily_cap","start_hour","end_hour","followup_days","max_followups","cc","signature","instructions"}
    fields = {k:v for k,v in fields.items() if k in allowed}
    if fields:
        sql = ",".join(f"{k}=?" for k in fields)
        with db() as c:
            c.execute(f"UPDATE campaigns SET {sql} WHERE id=?", (*fields.values(), cid))

def leads(campaign_id=None):
    with db() as c:
        if campaign_id:
            return c.execute("SELECT * FROM leads WHERE campaign_id=? ORDER BY created_at DESC", (campaign_id,)).fetchall()
        return c.execute("SELECT * FROM leads ORDER BY created_at DESC").fetchall()

def add_lead(row, campaign_id):
    email = str(row.get("email","")).strip().lower()
    company = str(row.get("company","")).strip()
    if not company or not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        return False, "Company and valid email are required."
    with db() as c:
        if c.execute("SELECT 1 FROM suppressions WHERE email=?", (email,)).fetchone():
            return False, "This address is on the suppression list."
        # Global duplicate check: do not recreate a draft or re-import an already processed contact.
        existing = c.execute("SELECT status FROM leads WHERE lower(email)=? LIMIT 1", (email,)).fetchone()
        if existing:
            return False, f"Already exists in OutreachAI (status: {existing['status']})."
        lid = uuid.uuid4().hex
        c.execute("""INSERT INTO leads(id,campaign_id,company,email,website,contact,title,industry,notes,status,created_at)
        VALUES(?,?,?,?,?,?,?,?,?,'Imported',?)""",
        (lid, campaign_id, company, email, str(row.get("website","") or ""),
         str(row.get("contact","") or ""), str(row.get("title","") or ""),
         str(row.get("industry","") or ""), str(row.get("notes","") or ""), now().isoformat()))
    log("Lead imported", f"{company} <{email}>", lid, campaign_id)
    return True, "Added"

def update_lead(lid, **fields):
    allowed = {"research","research_sources","subject","body","status","gmail_draft_id","gmail_message_id",
               "gmail_thread_id","sent_at","last_reply_check","followup_count","next_followup_at","opted_out"}
    fields = {k:v for k,v in fields.items() if k in allowed}
    if fields:
        sql = ",".join(f"{k}=?" for k in fields)
        with db() as c:
            c.execute(f"UPDATE leads SET {sql} WHERE id=?", (*fields.values(), lid))

def add_attachment(upload, campaign_id=None):
    name = Path(upload.name).name
    dest = ATTACHMENTS / (uuid.uuid4().hex + "_" + name.replace(" ", "_"))
    dest.write_bytes(upload.getvalue())
    with db() as c:
        c.execute("INSERT INTO attachments VALUES(?,?,?,?,?)",
                  (uuid.uuid4().hex, campaign_id, name, str(dest), now().isoformat()))
    return str(dest)

def attachments(campaign_id=None):
    with db() as c:
        return c.execute("SELECT * FROM attachments WHERE campaign_id IS NULL OR campaign_id=? ORDER BY created_at DESC",
                         (campaign_id,)).fetchall()

def log_list(limit=200):
    with db() as c:
        return c.execute("SELECT * FROM activity ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()

def suppress(email, reason="Unsubscribed"):
    email = email.strip().lower()
    if not email:
        return
    with db() as c:
        c.execute("INSERT OR REPLACE INTO suppressions VALUES(?,?,?)", (email, reason, now().isoformat()))
        c.execute("UPDATE leads SET opted_out=1,status='Opted out' WHERE lower(email)=?", (email,))
        c.execute("UPDATE followups SET status='Cancelled' WHERE lead_id IN (SELECT id FROM leads WHERE lower(email)=?)", (email,))
    log("Suppression added", f"{email}: {reason}")

def suppressions():
    with db() as c:
        return c.execute("SELECT * FROM suppressions ORDER BY created_at DESC").fetchall()

def ai_research(lead):
    provider = setting("provider", "gemini")
    prompt = f"""Research this company as a possible B2B software quality assurance prospect.
Company: {lead['company']}
Website: {lead['website'] or 'not provided'}
Contact: {lead['contact'] or 'not provided'} ({lead['title'] or 'role unknown'})
Industry: {lead['industry'] or 'unknown'}
Additional notes: {lead['notes'] or 'none'}

Research the company using available web search. Return:
1. Verified company overview and business model.
2. Products/services and evidence of software development or digital products.
3. Publicly evidenced technology/product signals.
4. Relevant recent developments if discoverable.
5. 2-4 plausible software testing opportunities, clearly labelled as hypotheses.
6. Best Testriq angle among manual, automation, API, web/mobile and regression testing.
7. Source URLs.
Do not invent facts, people, technologies, or problems. Separate verified facts from hypotheses."""
    tavily = os.getenv("TAVILY_API_KEY") or setting("tavily_api_key")
    sources, search_context = [], ""
    if tavily:
        try:
            rr = requests.post("https://api.tavily.com/search",
                json={"api_key":tavily,"query":f"{lead['company']} company products technology news software",
                      "search_depth":"advanced","max_results":8,"include_answer":True}, timeout=45)
            rr.raise_for_status()
            data = rr.json()
            search_context = json.dumps(data.get("answer","")) + "\n" + "\n".join(
                f"{x.get('title')}: {x.get('content')} URL: {x.get('url')}" for x in data.get("results",[]))
            sources = [x.get("url","") for x in data.get("results",[]) if x.get("url")]
        except Exception as e:
            search_context = f"Web search provider error: {e}"
    if provider == "openai":
        from openai import OpenAI
        key = os.getenv("OPENAI_API_KEY") or setting("openai_api_key")
        if not key:
            raise ValueError("Save your OpenAI API key in Settings.")
        client = OpenAI(api_key=key)
        try:
            response = client.responses.create(model=setting("openai_model","gpt-4.1-mini"),
                tools=[{"type":"web_search_preview"}],
                input=prompt + ("\n\nAdditional search results:\n" + search_context if search_context else ""))
            text = response.output_text
        except Exception:
            if not search_context:
                raise
            response = client.responses.create(model=setting("openai_model","gpt-4.1-mini"),
                input=prompt + "\n\nSearch results:\n" + search_context)
            text = response.output_text
    else:
        from google import genai
        from google.genai import types
        key = os.getenv("GEMINI_API_KEY") or setting("gemini_api_key")
        if not key:
            raise ValueError("Save your Gemini API key in Settings.")
        model = setting("gemini_model", "gemini-3.5-flash-lite").strip().removeprefix("models/")
        client = genai.Client(api_key=key)
        contents = prompt + ("\n\nAdditional web research:\n" + search_context if search_context else "")
        try:
            response = client.models.generate_content(model=model, contents=contents,
                config=types.GenerateContentConfig(tools=[types.Tool(google_search=types.GoogleSearch())]))
            text = response.text or ""
        except Exception as first_error:
            # Retry without the Google Search tool, but preserve a useful error if retry also fails.
            try:
                response = client.models.generate_content(model=model, contents=contents)
                text = response.text or ""
            except Exception:
                raise first_error
    return text, sources

def ai_write(lead, instructions, signature):
    provider = setting("provider", "gemini")
    prompt = f"""Write a highly personalized, concise B2B cold email for Testriq.
Company: {lead['company']}
Recipient: {lead['contact'] or 'there'} | Role: {lead['title'] or 'not provided'}
Email: {lead['email']}
Verified research and hypotheses:
{lead['research']}

Testriq offers a software testing solution covering Manual Testing, Automation Testing,
API Testing, Web & Mobile Testing, and Regression Testing.
Instructions: {instructions}
Required signature:
{signature}

Rules:
- Mention {lead['company']} naturally in the email body.
- Open with a specific, verified company observation from research.
- Make the testing angle relevant to the company's actual products/business.
- Never state an unverified QA problem as fact.
- Avoid generic flattery and exaggerated claims.
- Keep the email about 100-160 words.
- Include a subject line that is specific and interesting, not clickbait.
Return ONLY JSON: {{ "subject": "...", "body": "..." }}"""
    if provider == "openai":
        from openai import OpenAI
        key = os.getenv("OPENAI_API_KEY") or setting("openai_api_key")
        if not key:
            raise ValueError("Save your OpenAI API key in Settings.")
        client = OpenAI(api_key=key)
        raw = client.responses.create(model=setting("openai_model","gpt-4.1-mini"), input=prompt).output_text
    else:
        from google import genai
        from google.genai import types
        key = os.getenv("GEMINI_API_KEY") or setting("gemini_api_key")
        if not key:
            raise ValueError("Save your Gemini API key in Settings.")
        client = genai.Client(api_key=key)
        model = setting("gemini_model", "gemini-3.5-flash-lite").strip().removeprefix("models/")
        raw = client.models.generate_content(model=model, contents=prompt,
            config=types.GenerateContentConfig(response_mime_type="application/json")).text or ""
    raw = raw.strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)
    data = json.loads(raw)
    if not data.get("subject") or not data.get("body"):
        raise ValueError("AI response did not contain subject and body.")
    return data["subject"].strip(), data["body"].strip()

GMAIL_SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.send",
]


def _google_oauth_config():
    import streamlit as st

    client_id = st.secrets.get("GOOGLE_CLIENT_ID", "")
    client_secret = st.secrets.get("GOOGLE_CLIENT_SECRET", "")
    redirect_uri = st.secrets.get(
        "GOOGLE_REDIRECT_URI", "https://outreach-aipro.streamlit.app/"
    )
    if not client_id or not client_secret:
        raise RuntimeError(
            "Google OAuth credentials are missing. Add GOOGLE_CLIENT_ID and "
            "GOOGLE_CLIENT_SECRET in Streamlit app Settings → Secrets."
        )
    return {
        "web": {
            "client_id": client_id,
            "client_secret": client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [redirect_uri],
        }
    }, redirect_uri


def gmail_login_url():
    """Create the Google consent URL for the hosted Streamlit app."""
    import streamlit as st
    from google_auth_oauthlib.flow import Flow

    client_config, redirect_uri = _google_oauth_config()
    flow = Flow.from_client_config(client_config, scopes=GMAIL_SCOPES)
    flow.redirect_uri = redirect_uri
    auth_url, state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
    )
    # Store state in the app database because Google's redirect reloads the page
    # and may create a fresh Streamlit WebSocket session.
    save_setting("gmail_oauth_state", state)
    return auth_url


def complete_gmail_login(code, returned_state):
    """Exchange Google's callback code and keep credentials in this app session."""
    import streamlit as st
    from google_auth_oauthlib.flow import Flow

    expected_state = setting("gmail_oauth_state", "")
    if not expected_state or returned_state != expected_state:
        raise RuntimeError(
            "Google login session expired or state did not match. Click Connect Gmail and try again."
        )

    client_config, redirect_uri = _google_oauth_config()
    flow = Flow.from_client_config(
        client_config, scopes=GMAIL_SCOPES, state=expected_state
    )
    flow.redirect_uri = redirect_uri
    flow.fetch_token(code=code)
    creds = flow.credentials
    save_setting("gmail_credentials_json", creds.to_json())
    save_setting("gmail_oauth_state", "")

    address = gmail_profile()
    save_setting("connected_gmail", address)
    return address


def gmail_is_connected():
    return bool(setting("gmail_credentials_json", ""))


def gmail_service():
    import streamlit as st
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build

    credentials_json = setting("gmail_credentials_json", "")
    if not credentials_json:
        raise RuntimeError(
            "Gmail is not connected in this browser session. Click Connect Gmail first."
        )

    creds = Credentials.from_authorized_user_info(
        json.loads(credentials_json), GMAIL_SCOPES
    )
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        save_setting("gmail_credentials_json", creds.to_json())
    if not creds.valid:
        raise RuntimeError("Your Gmail login has expired. Please connect Gmail again.")
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def gmail_profile():
    return gmail_service().users().getProfile(userId="me").execute().get("emailAddress", "")

def make_message(to, subject, body, cc="", paths=None, reply_to=None):
    msg = EmailMessage()
    msg["To"] = to
    if cc.strip():
        msg["Cc"] = cc.strip()
    msg["Subject"] = subject
    if reply_to:
        msg["In-Reply-To"] = reply_to
        msg["References"] = reply_to
    msg["Message-ID"] = make_msgid()
    msg.set_content(body)
    for p in paths or []:
        path = Path(p)
        if path.exists():
            mime, _ = mimetypes.guess_type(str(path))
            mime = mime or "application/octet-stream"
            major, minor = mime.split("/", 1)
            msg.add_attachment(path.read_bytes(), maintype=major, subtype=minor, filename=path.name)
    return msg

def gmail_create_draft(lead, cc="", paths=None):
    service = gmail_service()
    msg = make_message(lead["email"], lead["subject"], lead["body"], cc, paths)
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    result = service.users().drafts().create(userId="me", body={"message":{"raw":raw}}).execute()
    return result["id"], result.get("message",{}).get("threadId","")

def gmail_send_draft(draft_id):
    """Send the existing reviewed Gmail draft, preserving Gmail-side edits and attachments."""
    if not draft_id:
        raise ValueError("This prospect has no Gmail draft ID.")
    result = gmail_service().users().drafts().send(
        userId="me", body={"id":draft_id}).execute()
    return result.get("id",""), result.get("threadId","")

def gmail_send(lead, cc="", paths=None):
    # Retained for explicitly invoked legacy/manual workflows; never called by the scheduler.
    service = gmail_service()
    msg = make_message(lead["email"], lead["subject"], lead["body"], cc, paths)
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    result = service.users().messages().send(userId="me", body={"raw":raw}).execute()
    return result["id"], result.get("threadId","")

def gmail_delete_draft(draft_id):
    gmail_service().users().drafts().delete(userId="me", id=draft_id).execute()

def has_reply(lead):
    if not lead["sent_at"]:
        return False
    service = gmail_service()
    after = datetime.fromisoformat(lead["sent_at"]).strftime("%Y/%m/%d")
    q = f"from:{lead['email']} after:{after}"
    res = service.users().messages().list(userId="me", q=q, maxResults=10).execute()
    return bool(res.get("messages"))

def create_followups_for_lead(lead, campaign):
    days = [int(x.strip()) for x in (campaign["followup_days"] or "").split(",") if x.strip().isdigit()]
    with db() as c:
        for i, d in enumerate(days[:int(campaign["max_followups"])], start=1):
            due = (datetime.fromisoformat(lead["sent_at"]) + timedelta(days=d)).astimezone().isoformat()
            c.execute("INSERT INTO followups VALUES(?,?,?,?, 'Scheduled','','','',?)",
                      (uuid.uuid4().hex, lead["id"], i, due, now().isoformat()))
        if days:
            c.execute("UPDATE leads SET next_followup_at=? WHERE id=?",
                ((datetime.fromisoformat(lead["sent_at"]) + timedelta(days=days[0])).astimezone().isoformat(), lead["id"]))

def process_due_followups():
    """Generate follow-up copy for review only. This function never sends email."""
    with db() as c:
        due = c.execute("""SELECT f.*,l.email,l.company,l.contact,l.title,l.research,l.sent_at,l.opted_out,
          l.campaign_id,l.followup_count,c.mode,c.cc,c.signature,c.instructions,c.daily_cap,c.start_hour,c.end_hour
          FROM followups f JOIN leads l ON l.id=f.lead_id JOIN campaigns c ON c.id=l.campaign_id
          WHERE f.status='Scheduled' AND f.due_at<=? AND l.opted_out=0
          AND l.status NOT IN ('Replied','Opted out','Bounced') AND c.status='Active'
          ORDER BY f.due_at LIMIT 30""", (now().isoformat(),)).fetchall()
    for f in due:
        try:
            lead = dict(f)
            if has_reply(lead):
                with db() as c:
                    c.execute("UPDATE leads SET status='Replied',next_followup_at='' WHERE id=?", (lead["lead_id"],))
                    c.execute("UPDATE followups SET status='Cancelled' WHERE lead_id=? AND status='Scheduled'", (lead["lead_id"],))
                log("Reply detected", "Follow-ups stopped", lead["lead_id"], lead["campaign_id"])
                continue
            body_prompt = f"""Write follow-up #{f['sequence_no']} to this earlier outreach.
Company: {f['company']}; recipient: {f['contact'] or 'there'}.
Original research: {f['research']}
Previous message was about Testriq's software testing solution.
Instructions: {f['instructions']}
Sign-off:
{f['signature']}
Return only JSON with subject and body."""
            provider = setting("provider", "gemini")
            if provider == "openai":
                from openai import OpenAI
                client = OpenAI(api_key=os.getenv("OPENAI_API_KEY") or setting("openai_api_key"))
                raw = client.responses.create(model=setting("openai_model","gpt-4.1-mini"), input=body_prompt).output_text
            else:
                from google import genai
                from google.genai import types
                client = genai.Client(api_key=os.getenv("GEMINI_API_KEY") or setting("gemini_api_key"))
                model = setting("gemini_model","gemini-3.5-flash-lite").strip().removeprefix("models/")
                raw = client.models.generate_content(model=model, contents=body_prompt,
                    config=types.GenerateContentConfig(response_mime_type="application/json")).text
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())
            data = json.loads(raw)
            subj = data.get("subject") or f"Re: {lead['company']} and software quality"
            textbody = data.get("body", "")
            with db() as c:
                c.execute("UPDATE followups SET subject=?,body=?,status='Ready' WHERE id=?",
                          (subj, textbody, f["id"]))
            log("Follow-up ready", "Review before manually sending; automatic sending is disabled.",
                lead["lead_id"], lead["campaign_id"])
        except Exception as e:
            log("Follow-up error", str(e), f["lead_id"], f["campaign_id"])

def within_send_window(start_hour=None, end_hour=None):
    h = now().hour
    start_hour = int(start_hour if start_hour is not None else setting("start_hour","9"))
    end_hour = int(end_hour if end_hour is not None else setting("end_hour","17"))
    return start_hour <= h < end_hour

def daily_sent_count():
    day = now().date().isoformat()
    with db() as c:
        r = c.execute("SELECT COUNT(*) n FROM leads WHERE status='Sent' AND substr(sent_at,1,10)=?", (day,)).fetchone()
    return r["n"]

def pending_followups():
    with db() as c:
        return c.execute("""SELECT f.*,l.company,l.email,l.contact,l.campaign_id FROM followups f
        JOIN leads l ON l.id=f.lead_id WHERE f.status IN ('Scheduled','Ready') ORDER BY f.due_at""").fetchall()

def send_followup(fid):
    """Explicit manual send helper; not called by any background processor."""
    with db() as c:
        f = c.execute("""SELECT f.*,l.email,l.company,l.campaign_id,l.opted_out,c.cc FROM followups f
        JOIN leads l ON l.id=f.lead_id JOIN campaigns c ON c.id=l.campaign_id WHERE f.id=?""", (fid,)).fetchone()
    if not f:
        raise ValueError("Follow-up not found.")
    if f["opted_out"]:
        raise ValueError("This lead opted out.")
    if not f["subject"] or not f["body"]:
        raise ValueError("Follow-up has not been generated yet.")
    if daily_sent_count() >= int(setting("daily_cap","25")):
        raise ValueError("Global daily sending cap reached.")
    if not within_send_window():
        raise ValueError("Outside the global sending window.")
    mid, tid = gmail_send({"email":f["email"],"subject":f["subject"],"body":f["body"]}, f["cc"], [])
    with db() as c:
        c.execute("UPDATE followups SET status='Sent' WHERE id=?", (fid,))
        c.execute("UPDATE leads SET followup_count=followup_count+1,gmail_message_id=?,gmail_thread_id=? WHERE id=?",
                  (mid, tid, f["lead_id"]))
    log("Follow-up sent manually", f"Sequence {f['sequence_no']}", f["lead_id"], f["campaign_id"])

def cancel_followup(fid):
    with db() as c:
        c.execute("UPDATE followups SET status='Cancelled' WHERE id=?", (fid,))

init_db()
