import io
import re
import ssl
import smtplib
import zipfile
import mimetypes
import xml.etree.ElementTree as ET
from email.message import EmailMessage
from pathlib import Path
from typing import Optional, List, Union
from fastapi import FastAPI, Request, UploadFile, File, Form, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
import pypdf

import job_fetcher
import matcher

app = FastAPI(title="JobHunter & Auto-Applier", version="2.1.0")

BASE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = BASE_DIR / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


class SearchRequest(BaseModel):
    keywords: Union[List[str], str] = ["Software Engineer", "Full Stack"]
    location: str = "Sri Lanka"
    date_filter: str = "past_week"  # past_24h, past_3d, past_week, past_month
    max_count: int = 50
    include_remote: bool = True
    profile: Optional[dict] = None
    applied_urls: Optional[List[str]] = []
    applied_keys: Optional[List[str]] = []


class PitchRequest(BaseModel):
    job: dict
    profile: Optional[dict] = None
    keywords: Optional[List[str]] = []


def extract_text_from_pdf_bytes(raw_bytes: bytes) -> str:
    text_parts = []
    try:
        reader = pypdf.PdfReader(io.BytesIO(raw_bytes))
        for page in reader.pages:
            t = page.extract_text()
            if t:
                text_parts.append(t)
    except Exception as e:
        print(f"PDF parse error: {e}")
    return "\n".join(text_parts).strip()


def extract_text_from_docx_bytes(raw_bytes: bytes) -> str:
    text_parts = []
    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
            if "word/document.xml" in zf.namelist():
                xml_content = zf.read("word/document.xml")
                root = ET.fromstring(xml_content)
                for p in root.iter():
                    if p.tag.endswith("}p"):
                        texts = [t.text for t in p.iter() if t.tag.endswith("}t") and t.text]
                        if texts:
                            text_parts.append("".join(texts))
    except Exception as e:
        print(f"DOCX parse error: {e}")
    return "\n".join(text_parts).strip()


@app.get("/", response_class=HTMLResponse)
async def index_page(request: Request):
    return templates.TemplateResponse(request=request, name="index.html", context={})


@app.get("/api/health")
async def health():
    return {"status": "ok", "version": "2.0.0", "storage": "client-localStorage"}


@app.post("/api/jobs/search")
async def search_jobs(req: SearchRequest):
    try:
        max_count = max(1, min(int(req.max_count or 50), 100))

        if isinstance(req.keywords, list):
            kw_list = [str(k).strip() for k in req.keywords if str(k).strip()]
        else:
            kw_list = [k.strip() for k in str(req.keywords or "").replace(";", ",").split(",") if k.strip()]

        result = job_fetcher.search_all_jobs(
            keywords=kw_list,
            location=req.location,
            date_filter=req.date_filter,
            max_count=max_count,
            include_remote=req.include_remote,
            applied_urls=set(req.applied_urls or []),
            applied_keys=set(req.applied_keys or []),
        )

        profile = req.profile or {}
        enhanced_jobs = []
        for j in result["jobs"]:
            pitch = matcher.generate_tailored_pitch(j, profile, kw_list)
            j["pitch"] = pitch
            j["match_score"] = pitch["match"]["score"]
            j["matched_skills"] = pitch["match"]["matched_skills"]
            j["highlight"] = pitch["match"]["highlight"]
            enhanced_jobs.append(j)

        # Sort: when targeting Sri Lanka, keep Sri Lanka local matches prioritized first, then by match score & date
        if result.get("is_sri_lanka"):
            enhanced_jobs.sort(
                key=lambda x: (1 if x.get("is_local_match") else 0, x.get("match_score", 0), x.get("posted_date", "")),
                reverse=True,
            )
        else:
            enhanced_jobs.sort(
                key=lambda x: (x.get("match_score", 0), x.get("posted_date", "")),
                reverse=True,
            )

        result["jobs"] = enhanced_jobs
        return result
    except Exception as e:
        print(f"Search endpoint error: {e}")
        return {
            "jobs": [],
            "total_fetched": 0,
            "shown_count": 0,
            "skipped_already_applied": 0,
            "source_counts": {},
            "date_filter": req.date_filter,
            "max_days": 7,
            "is_sri_lanka": job_fetcher.is_sri_lanka_location(req.location),
            "portal_links": job_fetcher.build_portal_links(
                req.keywords if isinstance(req.keywords, list) else [str(req.keywords or "")],
                req.location,
                7,
            ),
            "error": str(e),
        }


@app.post("/api/parse-cv")
async def parse_cv_file(file: UploadFile = File(...)):
    """Statelessly parses an uploaded CV (PDF/DOCX/DOC/TXT/MD) in memory and returns extracted text & fields.
    Nothing is written to disk — the client stores everything privately in browser localStorage/IndexedDB.
    """
    filename = file.filename or "cv.pdf"
    ext = Path(filename).suffix.lower()

    raw_bytes = await file.read()
    if len(raw_bytes) > 4.5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="CV file too large (max 4.5 MB)")

    extracted_text = ""
    if ext == ".pdf":
        extracted_text = extract_text_from_pdf_bytes(raw_bytes)
    elif ext == ".docx":
        extracted_text = extract_text_from_docx_bytes(raw_bytes)
    elif ext == ".doc":
        extracted_text = ""
    elif ext in (".txt", ".md"):
        extracted_text = raw_bytes.decode("utf-8", errors="ignore").strip()
    else:
        raise HTTPException(status_code=400, detail="Unsupported file type. Please upload PDF, DOCX, DOC, TXT, or MD.")

    detected = matcher.extract_profile_fields_from_cv(extracted_text)

    return {
        "status": "success",
        "filename": filename,
        "text": extracted_text,
        "text_length": len(extracted_text),
        "extracted_skills": detected.get("skills", []),
        "detected_fields": detected,
    }


def _send_smtp_message(smtp_host: str, smtp_port: int, smtp_user: str, smtp_password: str, msg: EmailMessage):
    context = ssl.create_default_context()
    port = int(smtp_port or 465)
    host = (smtp_host or "smtp.gmail.com").strip()
    user = smtp_user.strip()
    pwd = smtp_password.replace(" ", "").strip()

    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=8, context=context) as server:
            server.login(user, pwd)
            server.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=8) as server:
            server.ehlo()
            server.starttls(context=context)
            server.ehlo()
            server.login(user, pwd)
            server.send_message(msg)


@app.post("/api/email/send")
async def send_application_email(
    to_email: str = Form(...),
    subject: str = Form(...),
    body: str = Form(...),
    sender_name: str = Form(""),
    smtp_host: str = Form("smtp.gmail.com"),
    smtp_port: int = Form(465),
    smtp_user: str = Form(...),
    smtp_password: str = Form(...),
    cv_file: Optional[UploadFile] = File(None),
):
    """Statelessly sends a job application email WITH the attached CV document using the user's own SMTP credentials.
    Credentials and CV bytes are never stored or logged on the server.
    """
    to_clean = (to_email or "").strip()
    user_clean = (smtp_user or "").strip()
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", to_clean):
        raise HTTPException(status_code=400, detail="Invalid recipient email address.")
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", user_clean):
        raise HTTPException(status_code=400, detail="Invalid sender SMTP email address.")
    if not (smtp_password or "").strip():
        raise HTTPException(status_code=400, detail="SMTP App Password is required.")

    msg = EmailMessage()
    from_header = f"{sender_name.strip()} <{user_clean}>" if sender_name.strip() else user_clean
    msg["From"] = from_header
    msg["To"] = to_clean
    msg["Reply-To"] = user_clean
    msg["Subject"] = (subject or "Job Application").strip()
    msg.set_content(body or "")

    attached_filename = ""
    if cv_file is not None:
        cv_bytes = await cv_file.read()
        if len(cv_bytes) > 4.2 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="CV attachment too large (max 4.2 MB for serverless email).")
        if len(cv_bytes) > 0:
            attached_filename = Path(cv_file.filename or "CV.pdf").name
            ctype, _ = mimetypes.guess_type(attached_filename)
            if not ctype:
                ctype = "application/pdf" if attached_filename.lower().endswith(".pdf") else "application/octet-stream"
            maintype, subtype = ctype.split("/", 1)
            msg.add_attachment(cv_bytes, maintype=maintype, subtype=subtype, filename=attached_filename)

    try:
        _send_smtp_message(smtp_host, smtp_port, user_clean, smtp_password, msg)
    except smtplib.SMTPAuthenticationError:
        raise HTTPException(
            status_code=401,
            detail="SMTP login failed. For Gmail, enable 2-Step Verification and use a 16-character App Password (not your regular Gmail password).",
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Email delivery failed: {str(e)}")

    return {
        "status": "sent",
        "to": to_clean,
        "attached_cv": attached_filename or None,
    }


@app.post("/api/email/test")
async def test_smtp_connection(
    smtp_host: str = Form("smtp.gmail.com"),
    smtp_port: int = Form(465),
    smtp_user: str = Form(...),
    smtp_password: str = Form(...),
):
    """Tests the user's own SMTP credentials statelessly without storing anything."""
    context = ssl.create_default_context()
    port = int(smtp_port or 465)
    host = (smtp_host or "smtp.gmail.com").strip()
    user = (smtp_user or "").strip()
    pwd = (smtp_password or "").replace(" ", "").strip()

    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=8, context=context) as server:
                server.login(user, pwd)
        else:
            with smtplib.SMTP(host, port, timeout=8) as server:
                server.ehlo()
                server.starttls(context=context)
                server.ehlo()
                server.login(user, pwd)
        return {"status": "ok", "message": f"Connected to {host}:{port} as {user}"}
    except smtplib.SMTPAuthenticationError:
        raise HTTPException(
            status_code=401,
            detail="Authentication failed. For Gmail, use a 16-character Google App Password (myaccount.google.com/apppasswords).",
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"SMTP connection failed: {str(e)}")


@app.post("/api/pitch/generate")
async def regenerate_pitch(req: PitchRequest):
    pitch = matcher.generate_tailored_pitch(req.job, req.profile or {}, req.keywords or [])
    return {"status": "success", "pitch": pitch}


if __name__ == "__main__":
    import uvicorn
    print("Starting JobHunter (Serverless-Ready) on http://127.0.0.1:8000 ...")
    uvicorn.run("app:app", host="127.0.0.1", port=8000, reload=True)
