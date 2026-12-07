import io
from pathlib import Path
from typing import Optional, List, Union
from fastapi import FastAPI, Request, UploadFile, File, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
import pypdf

import job_fetcher
import matcher

app = FastAPI(title="JobHunter & Auto-Applier", version="2.0.0")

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
    """Statelessly parses an uploaded CV (PDF/TXT/MD) in memory and returns extracted text & fields.
    Nothing is written to disk — the client stores everything privately in browser localStorage.
    """
    filename = file.filename or "cv.pdf"
    ext = Path(filename).suffix.lower()

    raw_bytes = await file.read()
    if len(raw_bytes) > 4.5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="CV file too large (max 4.5 MB)")

    extracted_text = ""
    if ext == ".pdf":
        extracted_text = extract_text_from_pdf_bytes(raw_bytes)
    elif ext in (".txt", ".md"):
        extracted_text = raw_bytes.decode("utf-8", errors="ignore").strip()
    else:
        raise HTTPException(status_code=400, detail="Unsupported file type. Please upload PDF, TXT, or MD.")

    detected = matcher.extract_profile_fields_from_cv(extracted_text)

    return {
        "status": "success",
        "filename": filename,
        "text": extracted_text,
        "text_length": len(extracted_text),
        "extracted_skills": detected.get("skills", []),
        "detected_fields": detected,
    }


@app.post("/api/pitch/generate")
async def regenerate_pitch(req: PitchRequest):
    pitch = matcher.generate_tailored_pitch(req.job, req.profile or {}, req.keywords or [])
    return {"status": "success", "pitch": pitch}


if __name__ == "__main__":
    import uvicorn
    print("Starting JobHunter (Serverless-Ready) on http://127.0.0.1:8000 ...")
    uvicorn.run("app:app", host="127.0.0.1", port=8000, reload=True)
