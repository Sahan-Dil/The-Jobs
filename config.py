import os
import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)

PROFILE_FILE = DATA_DIR / "profile.json"
APPLIED_MD_FILE = BASE_DIR / "applied_jobs.md"
APPLIED_JSON_FILE = DATA_DIR / "applied_jobs.json"
SETTINGS_FILE = DATA_DIR / "settings.json"

DEFAULT_PROFILE = {
    "name": "Sahan Dilshan",
    "email": "sahandilshan.projects@gmail.com",
    "github": "https://github.com/sahan-Dil",
    "linkedin": "https://www.linkedin.com/in/sahan-dilshan/",
    "phone": "",
    "location": "Remote / Worldwide",
    "title": "Full Stack / Backend Software Engineer",
    "skills": [
        "Node.js", "TypeScript", "JavaScript", "Python", 
        "React", "Next.js", "Express", "RESTful APIs", "GraphQL",
        "AWS", "Docker", "PostgreSQL", "MongoDB", "Git", "CI/CD"
    ],
    "experience_summary": (
        "Experienced Software Engineer with a solid background in designing and scaling "
        "full-stack applications, resilient backend architectures, cloud services (AWS), "
        "and modern web technologies. Known for clean code, problem-solving, and delivering "
        "high-impact products."
    ),
    "custom_cv_text": "",
    "cv_file_name": "",
    "cv_file_path": ""
}

DEFAULT_SETTINGS = {
    "default_keywords": "Full Stack Developer, Software Engineer, Backend Engineer, Node.js",
    "default_location": "Remote",
    "default_date_filter": "past_week",  # past_24h, past_3d, past_week
    "default_max_results": 50,
    "gemini_api_key": ""
}

def load_profile() -> dict:
    if PROFILE_FILE.exists():
        try:
            with open(PROFILE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return {**DEFAULT_PROFILE, **data}
        except Exception:
            pass
    save_profile(DEFAULT_PROFILE)
    return DEFAULT_PROFILE

def save_profile(data: dict):
    with open(PROFILE_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

def load_settings() -> dict:
    if SETTINGS_FILE.exists():
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return {**DEFAULT_SETTINGS, **data}
        except Exception:
            pass
    save_settings(DEFAULT_SETTINGS)
    return DEFAULT_SETTINGS

def save_settings(data: dict):
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
