import json
import re
from datetime import datetime
from pathlib import Path
from config import APPLIED_MD_FILE, APPLIED_JSON_FILE

def normalize_key(company: str, title: str) -> str:
    c = re.sub(r'[^a-zA-Z0-9]', '', company.lower())
    t = re.sub(r'[^a-zA-Z0-9]', '', title.lower())
    return f"{c}_{t}"

def normalize_url(url: str) -> str:
    if not url:
        return ""
    # strip tracking parameters
    return url.split("?")[0].strip().rstrip("/")

def load_applied_records() -> list:
    if APPLIED_JSON_FILE.exists():
        try:
            with open(APPLIED_JSON_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []

def save_applied_records(records: list):
    with open(APPLIED_JSON_FILE, "w", encoding="utf-8") as f:
        json.dump(records, f, indent=2, ensure_ascii=False)
    sync_to_markdown(records)

def is_already_applied(url: str, company: str, title: str, records: list = None) -> bool:
    if records is None:
        records = load_applied_records()
    norm_url = normalize_url(url)
    norm_key = normalize_key(company, title)
    
    for r in records:
        if norm_url and normalize_url(r.get("url", "")) == norm_url:
            return True
        r_comp = r.get("company", "")
        r_title = r.get("title", "")
        if normalize_key(r_comp, r_title) == norm_key:
            return True
    return False

def record_application(job: dict, cover_letter: str = "", notes: str = "", status: str = "Applied") -> dict:
    records = load_applied_records()
    app_id = f"app_{int(datetime.now().timestamp() * 1000)}"
    entry = {
        "id": app_id,
        "date_applied": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "company": job.get("company", "").strip(),
        "title": job.get("title", "").strip(),
        "location": job.get("location", "Remote").strip(),
        "source": job.get("source", "Web").strip(),
        "url": job.get("url", "").strip(),
        "status": status,
        "notes": notes,
        "cover_letter": cover_letter
    }
    records.insert(0, entry)
    save_applied_records(records)
    return entry

def update_application_status(app_id: str, new_status: str, notes: str = None) -> bool:
    records = load_applied_records()
    updated = False
    for r in records:
        if r.get("id") == app_id:
            r["status"] = new_status
            if notes is not None:
                r["notes"] = notes
            updated = True
            break
    if updated:
        save_applied_records(records)
    return updated

def delete_application(app_id: str) -> bool:
    records = load_applied_records()
    new_records = [r for r in records if r.get("id") != app_id]
    if len(new_records) != len(records):
        save_applied_records(new_records)
        return True
    return False

def sync_to_markdown(records: list):
    md_lines = [
        "# 📋 Job Application Tracker",
        "",
        f"> Last updated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | Total Tracked: **{len(records)}**",
        "",
        "## Summary Table",
        "",
        "| Date | Company | Role | Location | Source | Status | Link |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |"
    ]
    
    for r in records:
        link = f"[View Posting]({r.get('url')})" if r.get("url") else "Direct/Email"
        md_lines.append(
            f"| {r.get('date_applied', '')} | **{r.get('company', '')}** | {r.get('title', '')} | {r.get('location', '')} | {r.get('source', '')} | `{r.get('status', 'Applied')}` | {link} |"
        )
    
    md_lines.append("\n---\n")
    md_lines.append("## Detailed Application Logs & Pitch Records\n")
    
    for r in records:
        md_lines.append(f"### {r.get('company', '')} - {r.get('title', '')}")
        md_lines.append(f"- **Applied On**: {r.get('date_applied', '')}")
        md_lines.append(f"- **Status**: `{r.get('status', 'Applied')}`")
        md_lines.append(f"- **Location**: {r.get('location', 'Remote')}")
        if r.get("url"):
            md_lines.append(f"- **URL**: {r.get('url')}")
        if r.get("notes"):
            md_lines.append(f"- **Notes**: {r.get('notes')}")
        if r.get("cover_letter"):
            md_lines.append("\n**Tailored Pitch / Cover Letter Used:**")
            md_lines.append("```text")
            md_lines.append(r.get("cover_letter", "").strip())
            md_lines.append("```")
        md_lines.append("\n---\n")
        
    with open(APPLIED_MD_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(md_lines))
