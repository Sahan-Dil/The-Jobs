import re

COMMON_TECH_SKILLS = [
    # Languages
    "python", "javascript", "typescript", "java", "c#", "c++", "go", "golang",
    "rust", "php", "ruby", "swift", "kotlin", "dart", "scala", "sql", "r",
    # Frontend & Mobile
    "react", "react native", "next.js", "nextjs", "vue", "vue.js", "angular",
    "svelte", "tailwind", "html", "css", "flutter", "android", "ios", "redux",
    # Backend & APIs
    "node.js", "nodejs", "express", "nestjs", "fastapi", "django", "flask",
    "spring boot", "spring", ".net", "asp.net", "laravel", "rails", "graphql",
    "rest", "restful", "microservices", "grpc", "websockets",
    # Cloud & DevOps
    "aws", "azure", "gcp", "docker", "kubernetes", "k8s", "terraform", "ci/cd",
    "github actions", "jenkins", "linux", "nginx", "serverless", "lambda", "vercel",
    # Databases
    "postgresql", "postgres", "mysql", "mongodb", "redis", "elasticsearch",
    "firebase", "supabase", "dynamodb", "oracle", "sql server", "nosql",
    # Data / AI / ML
    "machine learning", "deep learning", "nlp", "llm", "tensorflow", "pytorch",
    "pandas", "numpy", "spark", "power bi", "tableau", "data analysis", "etl",
    # QA & Testing
    "selenium", "playwright", "cypress", "jest", "junit", "postman", "qa",
    "automation testing", "manual testing", "jmeter",
    # Design & Product & Management
    "figma", "ui/ux", "adobe xd", "photoshop", "agile", "scrum", "jira",
    "git", "project management", "product management", "seo", "digital marketing",
    "sap", "salesforce", "excel", "accounting", "finance"
]

DISPLAY_SKILL_MAP = {
    "node.js": "Node.js", "nodejs": "Node.js", "next.js": "Next.js", "nextjs": "Next.js",
    "vue.js": "Vue.js", "typescript": "TypeScript", "javascript": "JavaScript",
    "postgresql": "PostgreSQL", "postgres": "PostgreSQL", "mysql": "MySQL",
    "mongodb": "MongoDB", "graphql": "GraphQL", "fastapi": "FastAPI",
    "nestjs": "NestJS", "c#": "C#", "c++": "C++", ".net": ".NET", "asp.net": "ASP.NET",
    "aws": "AWS", "gcp": "GCP", "k8s": "Kubernetes", "ci/cd": "CI/CD",
    "sql": "SQL", "nosql": "NoSQL", "html": "HTML", "css": "CSS", "php": "PHP",
    "ios": "iOS", "ui/ux": "UI/UX", "qa": "QA", "nlp": "NLP", "llm": "LLM",
    "etl": "ETL", "seo": "SEO", "sap": "SAP", "power bi": "Power BI",
    "github actions": "GitHub Actions", "spring boot": "Spring Boot",
    "react native": "React Native", "sql server": "SQL Server",
    "rest": "REST APIs", "restful": "RESTful APIs", "grpc": "gRPC",
}


def format_skill(s: str) -> str:
    low = s.lower().strip()
    if low in DISPLAY_SKILL_MAP:
        return DISPLAY_SKILL_MAP[low]
    return s.upper() if len(low) <= 3 else s.title()


def extract_skills_from_text(text: str) -> list:
    if not text:
        return []
    text_lower = text.lower()
    found = []
    for skill in COMMON_TECH_SKILLS:
        if any(ch in skill for ch in (" ", ".", "#", "+", "/")):
            if skill in text_lower:
                found.append(format_skill(skill))
        else:
            pat = rf"\b{re.escape(skill)}\b"
            if re.search(pat, text_lower):
                found.append(format_skill(skill))
    return sorted(list(dict.fromkeys(found)))


def extract_profile_fields_from_cv(text: str) -> dict:
    """Statelessly extracts helpful profile fields (email, phone, github, linkedin, skills, name) from CV text."""
    detected = {
        "skills": extract_skills_from_text(text),
        "email": "",
        "phone": "",
        "github": "",
        "linkedin": "",
        "name": "",
    }
    if not text:
        return detected

    email_m = re.search(r"[\w\.\-+]+@[\w\.-]+\.[a-zA-Z]{2,}", text)
    if email_m:
        detected["email"] = email_m.group(0).strip()

    gh_m = re.search(r"(?:https?://)?(?:www\.)?github\.com/[a-zA-Z0-9_\-]+", text, re.I)
    if gh_m:
        url = gh_m.group(0).strip()
        detected["github"] = url if url.startswith("http") else f"https://{url}"

    li_m = re.search(r"(?:https?://)?(?:www\.)?linkedin\.com/in/[a-zA-Z0-9_\-%]+", text, re.I)
    if li_m:
        url = li_m.group(0).strip()
        detected["linkedin"] = url if url.startswith("http") else f"https://{url}"

    # Phone number (supports +94 7x xxx xxxx, 07x-xxxxxxx, +1 ..., etc.)
    phone_m = re.search(r"(?:\+?\d{1,3}[\s\-]?)?(?:\(?\d{2,4}\)?[\s\-]?)\d{3,4}[\s\-]?\d{3,4}", text)
    if phone_m:
        cand = phone_m.group(0).strip()
        digits = re.sub(r"\D", "", cand)
        if 9 <= len(digits) <= 15:
            detected["phone"] = cand

    # Guess candidate name from first clean short line (2-4 alphabetic words)
    for line in text.splitlines()[:8]:
        clean = re.sub(r"[^a-zA-Z\s\.]", "", line).strip()
        words = [w for w in clean.split() if len(w) > 1]
        if 2 <= len(words) <= 4 and len(clean) <= 40:
            low = clean.lower()
            if not any(bad in low for bad in ("curriculum", "resume", "cv", "profile", "summary", "contact", "email", "phone")):
                detected["name"] = clean.title()
                break

    return detected


def calculate_match(job_title: str, job_desc: str, profile: dict, search_keywords: list = None) -> dict:
    title_lower = (job_title or "").lower()
    desc_lower = (job_desc or "").lower()
    combined_text = f"{title_lower} {desc_lower}"

    profile = profile or {}
    user_skills = profile.get("skills") or []
    user_title = (profile.get("title") or "").lower()

    # 1. Check skills overlap
    matched_skills = []
    for s in user_skills:
        s_low = str(s).lower().strip()
        if not s_low:
            continue
        if any(ch in s_low for ch in (" ", ".", "#", "+", "/")):
            if s_low in combined_text:
                matched_skills.append(s)
        else:
            if re.search(rf"\b{re.escape(s_low)}\b", combined_text):
                matched_skills.append(s)

    # Also detect skills mentioned in job that appear in user's CV text
    cv_text_lower = (profile.get("custom_cv_text") or "").lower()
    if cv_text_lower and len(matched_skills) < 6:
        job_skills = extract_skills_from_text(combined_text)
        for js in job_skills:
            if js not in matched_skills and js.lower() in cv_text_lower:
                matched_skills.append(js)

    # 2. Check role title alignment with user's target title & search keywords
    title_score = 0
    role_tokens = [w for w in re.split(r"[\s/,|\-]+", user_title) if len(w) > 2]
    for tok in role_tokens:
        if tok in title_lower:
            title_score += 14
    if search_keywords:
        for kw in search_keywords:
            k_low = str(kw).lower().strip()
            if k_low and k_low in title_lower:
                title_score += 18
            elif k_low and k_low in combined_text:
                title_score += 8

    title_score = min(title_score, 48)
    skills_score = min(len(matched_skills) * 11, 48)

    # Base score if user hasn't configured skills yet
    if not user_skills and not cv_text_lower:
        total_score = min(max(55 + title_score // 2, 50), 92)
    else:
        total_score = min(max(38 + title_score + skills_score, 42), 98)

    return {
        "score": total_score,
        "matched_skills": matched_skills[:8],
        "highlight": (
            f"{len(matched_skills)} skills aligned ({', '.join(matched_skills[:4])})"
            if matched_skills
            else "Matched by search keywords & role alignment"
        ),
    }


def generate_tailored_pitch(job: dict, profile: dict = None, search_keywords: list = None) -> dict:
    """
    Statelessly generates a tailored short cover letter / email pitch and LinkedIn DM
    customized to the specific user's profile and target job.
    """
    profile = profile or {}
    company = (job.get("company") or "the team").strip()
    title = (job.get("title") or "the open role").strip()

    match_data = calculate_match(title, job.get("description", ""), profile, search_keywords)
    matched_skills = match_data["matched_skills"] or (profile.get("skills") or [])[:4]

    name = (profile.get("name") or "").strip() or "[Your Name]"
    email = (profile.get("email") or "").strip()
    phone = (profile.get("phone") or "").strip()
    github = (profile.get("github") or "").strip()
    linkedin = (profile.get("linkedin") or "").strip()
    cv_public_url = (profile.get("cv_public_url") or "").strip()
    user_title = (profile.get("title") or "").strip() or "professional"
    summary = (profile.get("experience_summary") or "").strip()

    skills_str = ", ".join(matched_skills[:4]) if matched_skills else "the required technologies and workflows"
    subject = f"Application: {title} - {name}"

    intro_body = (
        summary
        if summary
        else f"As an experienced {user_title} with hands-on expertise in {skills_str}, I focus on delivering reliable, high-impact results."
    )

    links_lines = []
    if cv_public_url:
        links_lines.append(f"• CV / Resume: {cv_public_url}")
    if linkedin:
        links_lines.append(f"• LinkedIn: {linkedin}")
    if github:
        links_lines.append(f"• GitHub / Portfolio: {github}")
    links_block = ""
    if links_lines:
        links_block = "\nYou can review my background here:\n" + "\n".join(links_lines) + "\n"

    contact_lines = [name]
    if email:
        contact_lines.append(email)
    if phone:
        contact_lines.append(phone)
    signature = "\n".join(contact_lines)

    cover_letter = f"""Hi {company} Hiring Team,

I am writing to express my strong interest in the {title} position at {company}.

{intro_body}

Why I believe I am a strong fit for {company}:
• Relevant Expertise: Hands-on experience with {skills_str} directly aligned with this role.
• Execution & Quality: Proven track record delivering dependable work with clean standards and ownership.
• Immediate Value: Quick to onboard, collaborate across teams, and contribute meaningfully from day one.
{links_block}
I have attached my CV for your review and would welcome the opportunity to discuss how I can contribute to {company}.

Best regards,

{signature}"""

    dm_link = f" ({linkedin or github})" if (linkedin or github) else ""
    linkedin_note = (
        f"Hi! I saw the {title} opening at {company} and would love to connect. "
        f"I bring hands-on experience in {skills_str} and would be excited to contribute to your team{dm_link}. "
        f"Best, {name}"
    )

    return {
        "subject": subject,
        "cover_letter": cover_letter.strip(),
        "linkedin_note": linkedin_note.strip(),
        "match": match_data,
        "prefilled_form": {
            "name": name,
            "email": email,
            "github": github,
            "linkedin": linkedin,
            "phone": phone,
            "location": profile.get("location", ""),
            "website": github or linkedin,
        },
    }
