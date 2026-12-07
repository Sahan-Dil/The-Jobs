import re
import json
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import xml.etree.ElementTree as ET
import requests
from bs4 import BeautifulSoup

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

SRI_LANKA_TERMS = [
    "sri lanka", "srilanka", "colombo", "kandy", "galle", "negombo",
    "gampaha", "dehiwala", "kalutara", "jaffna", "matara", "kurunegala",
    "nugegoda", "maharagama", "moratuwa", "malabe", "rajagiriya",
    "battaramulla", "kotte", "kelaniya", "panadura", "ratnapura",
    "anuradhapura", "badulla", "trincomalee", "batticaloa", "lk", "ceylon"
]

WORLDWIDE_TERMS = [
    "worldwide", "anywhere", "global", "remote", "international",
    "apac", "asia", "south asia", "emea", "any location", "work from anywhere"
]

KEYWORD_SYNONYMS = {
    "node.js": ["node.js", "nodejs", "node js"],
    "nodejs": ["node.js", "nodejs", "node js"],
    "next.js": ["next.js", "nextjs", "next js"],
    "nextjs": ["next.js", "nextjs", "next js"],
    "react": ["react", "reactjs", "react.js"],
    "reactjs": ["react", "reactjs", "react.js"],
    "full stack": ["full stack", "full-stack", "fullstack"],
    "fullstack": ["full stack", "full-stack", "fullstack"],
    "full-stack": ["full stack", "full-stack", "fullstack"],
    "backend": ["backend", "back-end", "back end"],
    "back-end": ["backend", "back-end", "back end"],
    "frontend": ["frontend", "front-end", "front end"],
    "front-end": ["frontend", "front-end", "front end"],
    "devops": ["devops", "dev ops", "sre", "site reliability"],
    "qa": ["qa", "quality assurance", "test engineer", "sdet"],
    "ui/ux": ["ui/ux", "ui ux", "ux", "product designer"],
    ".net": [".net", "dotnet", "c#", "asp.net"],
    "dotnet": [".net", "dotnet", "c#", "asp.net"],
    "ai": ["ai", "artificial intelligence", "machine learning", "ml", "llm"],
    "ml": ["ml", "machine learning", "ai", "data scientist"],
}


def normalize_key(company: str, title: str) -> str:
    c = re.sub(r"[^a-zA-Z0-9]", "", (company or "").lower())
    t = re.sub(r"[^a-zA-Z0-9]", "", (title or "").lower())
    return f"{c}_{t}"


def normalize_url(url: str) -> str:
    if not url:
        return ""
    u = url.strip()
    try:
        parsed = urllib.parse.urlsplit(u)
        # Keep identifying query params (e.g. TopJobs jc/ac/ec/rid, id) and strip only tracking params
        if parsed.query:
            q_pairs = urllib.parse.parse_qsl(parsed.query, keep_blank_values=False)
            tracking_prefixes = ("utm_", "ref", "tracking", "position", "pagenum", "trk", "fbclid", "gclid")
            kept = [(k, v) for k, v in q_pairs if not k.lower().startswith(tracking_prefixes)]
            clean_query = urllib.parse.urlencode(kept)
            return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path.rstrip("/"), clean_query, "")).lower()
        return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path.rstrip("/"), "", "")).lower()
    except Exception:
        return u.rstrip("/").lower()


def is_sri_lanka_location(location: str) -> bool:
    loc = (location or "").strip().lower()
    if not loc:
        return False
    for term in SRI_LANKA_TERMS:
        if term == "lk":
            if re.search(r"\blk\b", loc):
                return True
        elif term in loc:
            return True
    return False


def is_remote_only_location(location: str) -> bool:
    loc = (location or "").strip().lower()
    if not loc:
        return True
    if is_sri_lanka_location(loc):
        return False
    return loc in ("remote", "worldwide", "anywhere", "global", "worldwide remote", "remote / worldwide")


def parse_iso_or_epoch(val) -> datetime:
    if not val:
        return datetime.now(timezone.utc)
    if isinstance(val, (int, float)):
        try:
            return datetime.fromtimestamp(val, tz=timezone.utc)
        except Exception:
            return datetime.now(timezone.utc)
    val_str = str(val).strip()
    try:
        clean_str = val_str.replace("Z", "+00:00")
        dt = datetime.fromisoformat(clean_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        pass
    try:
        dt = parsedate_to_datetime(val_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        pass
    # TopJobs format: "Mon Dec 07 2026"
    for fmt in ("%a %b %d %Y", "%Y-%m-%d", "%d %b %Y", "%b %d, %Y"):
        try:
            dt = datetime.strptime(val_str, fmt).replace(tzinfo=timezone.utc)
            return dt
        except Exception:
            continue
    return datetime.now(timezone.utc)


def parse_relative_days(text: str) -> float:
    if not text:
        return 0.5
    t = text.lower().strip()
    if any(w in t for w in ("just now", "today", "second", "minute", "hour")):
        return 0.1
    if "yesterday" in t:
        return 1.0
    m = re.search(r"(\d+)\s*day", t)
    if m:
        return float(m.group(1))
    m = re.search(r"(\d+)\s*week", t)
    if m:
        return float(m.group(1)) * 7.0
    m = re.search(r"(\d+)\s*month", t)
    if m:
        return float(m.group(1)) * 30.0
    return 1.0


def clean_html(raw_html: str) -> str:
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "html.parser")
    text = soup.get_text(separator=" ", strip=True)
    return re.sub(r"\s+", " ", text).strip()


def expand_keywords(kw_list: list) -> list:
    expanded = []
    for kw in kw_list:
        k = kw.strip().lower()
        if not k:
            continue
        expanded.append(k)
        if k in KEYWORD_SYNONYMS:
            expanded.extend(KEYWORD_SYNONYMS[k])
    return list(dict.fromkeys(expanded))


def match_keywords(text: str, kw_list: list) -> bool:
    if not kw_list:
        return True
    text_lower = (text or "").lower()
    expanded = expand_keywords(kw_list)
    for kw in expanded:
        if len(kw) <= 2:
            if re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", text_lower):
                return True
        elif any(ch in kw for ch in (".", "/", "+", "#")):
            if re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", text_lower):
                return True
        else:
            if re.search(rf"\b{re.escape(kw)}\b", text_lower):
                return True
    return False


def is_worldwide_or_region_compatible(job_loc: str, target_location: str, is_sl: bool) -> bool:
    """Checks whether a remote job's geographic restriction allows the user's target location."""
    jloc = (job_loc or "").strip().lower()
    tloc = (target_location or "").strip().lower()

    if not jloc:
        return True

    # Direct match with user's target location
    if tloc and tloc not in ("remote", "worldwide", "anywhere", "global"):
        if tloc in jloc:
            return True
        if is_sl and any(term in jloc for term in ("sri lanka", "colombo", "apac", "asia", "south asia")):
            return True

    # Explicitly restricted to regions that exclude Sri Lanka / general global
    restricted_patterns = [
        "usa only", "us only", "united states only", "uk only", "canada only",
        "europe only", "eu only", "latam only", "north america only",
        "germany only", "australia only", "us citizens", "must be in the us",
        "united states", "u.s. only", "americas only", "brazil only"
    ]
    if is_sl:
        # Must explicitly be worldwide / anywhere / APAC / Sri Lanka
        for bad in restricted_patterns:
            if bad in jloc:
                return False
        if any(w in jloc for w in ("worldwide", "anywhere", "global", "international", "apac", "asia", "sri lanka", "colombo")):
            return True
        if jloc in ("remote", "any", "all"):
            return True
        return False

    # When user searches "Remote" or "Worldwide"
    if is_remote_only_location(target_location):
        return True

    # Other specific country/city: match target or worldwide
    if any(w in jloc for w in ("worldwide", "anywhere", "global", "remote")):
        for bad in restricted_patterns:
            if bad in jloc and tloc not in bad:
                return False
        return True
    return tloc in jloc


# ============================================================
# SOURCE 1: LinkedIn Guest Public Job Search (Global + Sri Lanka!)
# ============================================================
def fetch_linkedin(kw_list: list, location: str, max_days: int, max_count: int) -> list:
    results = []
    headers = {
        "User-Agent": USER_AGENT,
        "Accept-Language": "en-US,en;q=0.9",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }

    if max_days <= 1:
        f_tpr = "r86400"
    elif max_days <= 3:
        f_tpr = "r259200"
    elif max_days <= 7:
        f_tpr = "r604800"
    else:
        f_tpr = "r2592000"

    # Build clean LinkedIn boolean OR query (max 4 keywords so URL stays clean)
    clean_kws = [k.strip() for k in kw_list[:4] if k.strip()]
    if not clean_kws:
        clean_kws = ["Software Engineer"]

    if len(clean_kws) == 1:
        query_attempts = [clean_kws[0]]
    else:
        or_query = " OR ".join(clean_kws)
        query_attempts = [or_query, clean_kws[0]]

    search_loc = location.strip() if location and location.strip() else "Worldwide"
    is_remote_req = is_remote_only_location(search_loc)
    if is_remote_req:
        search_loc = "Worldwide"

    seen_urls = set()
    for q_idx, query_str in enumerate(query_attempts):
        if len(results) >= max_count:
            break
        if q_idx > 0 and len(results) >= 5:
            break
        # Fetch up to 2 pages (20 results) quickly
        for start in (0, 10):
            if len(results) >= max_count:
                break
            params = {
                "keywords": query_str,
                "location": search_loc,
                "f_TPR": f_tpr,
                "start": start,
            }
            if is_remote_req:
                params["f_WT"] = "2"

            try:
                resp = requests.get(
                    "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search",
                    params=params,
                    headers=headers,
                    timeout=5,
                )
                if resp.status_code != 200:
                    break

                soup = BeautifulSoup(resp.text, "html.parser")
                cards = soup.find_all("li")
                if not cards:
                    break

                for card in cards:
                    title_el = card.find("h3", class_="base-search-card__title")
                    comp_el = card.find("h4", class_="base-search-card__subtitle")
                    loc_el = card.find("span", class_="job-search-card__location")
                    link_el = card.find("a", class_="base-card__full-link")
                    time_el = card.find("time")

                    if not title_el or not link_el:
                        continue

                    title = title_el.get_text(strip=True)
                    company = comp_el.get_text(strip=True) if comp_el else "Company"
                    loc = loc_el.get_text(strip=True) if loc_el else search_loc
                    job_url = link_el.get("href", "").split("?")[0].strip()

                    if not job_url or job_url in seen_urls:
                        continue
                    seen_urls.add(job_url)

                    posted_dt = time_el.get("datetime") if time_el and time_el.get("datetime") else ""
                    posted_txt = time_el.get_text(strip=True) if time_el else "Recently"
                    if posted_dt:
                        posted_str = posted_dt[:10]
                    else:
                        days_ago = parse_relative_days(posted_txt)
                        posted_str = (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%d")

                    results.append({
                        "id": f"li_{abs(hash(job_url)) % 10000000}",
                        "title": title,
                        "company": company,
                        "location": loc,
                        "url": job_url,
                        "posted_date": posted_str,
                        "source": "LinkedIn",
                        "description": f"{title} at {company} ({loc}). Posted {posted_txt} on LinkedIn. Click 'Open Posting Link' to view full JD and apply via LinkedIn.",
                        "apply_type": "link",
                        "apply_email": "",
                        "salary": "",
                        "is_local_match": is_sri_lanka_location(loc) if is_sri_lanka_location(location) else True,
                    })
                    if len(results) >= max_count:
                        break
            except Exception as e:
                print(f"LinkedIn fetch error: {e}")
                break

    return results


# ============================================================
# SOURCE 2: TopJobs.lk (Sri Lanka's #1 Job Board)
# ============================================================
def _parse_topjobs_rows(html: str, cutoff: datetime, kw_list: list, require_kw_filter: bool, target_city: str = "") -> list:
    items = []
    soup = BeautifulSoup(html, "html.parser")
    rows = soup.find_all("tr", id=re.compile(r"^tr\d+"))

    for row in rows:
        try:
            h2 = row.find("h2")
            h1 = row.find("h1")
            if not h2:
                continue
            title = h2.get_text(" ", strip=True)
            company = h1.get_text(" ", strip=True) if h1 else "Sri Lanka Employer"

            tds = row.find_all("td")
            desc_short = tds[3].get_text(" ", strip=True) if len(tds) > 3 else ""
            open_date_str = tds[4].get_text(" ", strip=True) if len(tds) > 4 else ""
            close_date_str = tds[5].get_text(" ", strip=True) if len(tds) > 5 else ""
            loc_raw = tds[6].get_text(" ", strip=True) if len(tds) > 6 else "Sri Lanka"

            pub_date = parse_iso_or_epoch(open_date_str)
            if pub_date < cutoff:
                continue

            combined = f"{title} {company} {desc_short}"
            if require_kw_filter and not match_keywords(combined, kw_list):
                continue

            # If user specifically typed a Sri Lankan city like "Kandy" or "Galle", prefer it (but don't drop "Sri Lanka" / "Colombo" if they typed "Sri Lanka")
            if target_city and target_city not in ("sri lanka", "srilanka", "lk", "ceylon"):
                if target_city not in loc_raw.lower() and "remote" not in loc_raw.lower() and "island" not in loc_raw.lower():
                    continue

            # Extract direct vacancy URL from onclick="createAlert('0','DEFZZZ','0001579106','DEFZZZ',...)"
            onclick = row.get("onclick", "")
            m = re.search(r"createAlert\('([^']*)','([^']*)','([^']*)','([^']*)'", onclick)
            if m:
                rid, ac, jc, ec = m.groups()
                job_url = (
                    f"https://www.topjobs.lk/employer/JobAdvertismentServlet"
                    f"?rid={rid}&ac={ac}&jc={jc}&ec={ec}&pg=applicant/vacancybyfunctionalarea.jsp"
                )
            else:
                jc_span = row.find("span", id=re.compile(r"^hdnJC"))
                jc = jc_span.get_text(strip=True) if jc_span else ""
                job_url = f"https://www.topjobs.lk/applicant/vacancybyfunctionalarea.jsp?FA=SDQ#{jc}"

            loc_display = f"{loc_raw}, Sri Lanka" if loc_raw and "sri lanka" not in loc_raw.lower() else (loc_raw or "Sri Lanka")
            full_desc = f"{title} at {company} ({loc_display})."
            if desc_short and desc_short.lower() != "please refer the vacancy":
                full_desc += f" {desc_short}"
            if close_date_str:
                full_desc += f" Closing Date: {close_date_str}."

            items.append({
                "id": f"tj_{abs(hash(job_url + title)) % 10000000}",
                "title": title,
                "company": company,
                "location": loc_display,
                "url": job_url,
                "posted_date": pub_date.strftime("%Y-%m-%d"),
                "source": "TopJobs.lk",
                "description": full_desc[:1200],
                "apply_type": "link",
                "apply_email": "",
                "salary": "",
                "is_local_match": True,
            })
        except Exception:
            continue
    return items


def fetch_topjobs(kw_list: list, location: str, cutoff: datetime, max_count: int) -> list:
    headers = {"User-Agent": USER_AGENT}
    results = []
    seen = set()

    loc_lower = (location or "").strip().lower()
    target_city = ""
    for city in ("colombo", "kandy", "galle", "negombo", "gampaha", "jaffna", "matara", "kurunegala", "dehiwala", "kalutara"):
        if city in loc_lower:
            target_city = city
            break

    # 1. Keyword POST searches on TopJobs (up to 3 user keywords)
    search_kws = [k.strip() for k in kw_list[:3] if k.strip()]
    for kw in search_kws:
        if len(results) >= max_count:
            break
        try:
            resp = requests.post(
                "https://www.topjobs.lk/applicant/vacancybyfunctionalarea.jsp",
                data={"txtKeyWord": kw, "FA": "ALL"},
                headers=headers,
                timeout=6,
            )
            if resp.status_code == 200:
                parsed = _parse_topjobs_rows(resp.text, cutoff, kw_list, require_kw_filter=True, target_city=target_city)
                for item in parsed:
                    k = normalize_key(item["company"], item["title"])
                    if k not in seen:
                        seen.add(k)
                        results.append(item)
                        if len(results) >= max_count:
                            break
        except Exception as e:
            print(f"TopJobs POST error ({kw}): {e}")

    # 2. Also scan TopJobs IT-Software/DB/QA/Web feed (FA=SDQ) and filter locally for broader matches
    if len(results) < max_count:
        try:
            resp = requests.get(
                "https://www.topjobs.lk/applicant/vacancybyfunctionalarea.jsp?FA=SDQ",
                headers=headers,
                timeout=6,
            )
            if resp.status_code == 200:
                parsed = _parse_topjobs_rows(resp.text, cutoff, kw_list, require_kw_filter=bool(kw_list), target_city=target_city)
                for item in parsed:
                    k = normalize_key(item["company"], item["title"])
                    if k not in seen:
                        seen.add(k)
                        results.append(item)
                        if len(results) >= max_count:
                            break
        except Exception as e:
            print(f"TopJobs SDQ error: {e}")

    return results


# ============================================================
# SOURCE 3: IKMAN.lk Jobs (Sri Lanka)
# ============================================================
def fetch_ikman(kw_list: list, max_days: int, max_count: int) -> list:
    headers = {"User-Agent": USER_AGENT}
    results = []
    seen = set()

    search_kws = [k.strip() for k in kw_list[:2] if k.strip()] or ["software"]
    for kw in search_kws:
        if len(results) >= max_count:
            break
        try:
            url = f"https://ikman.lk/en/ads/sri-lanka/jobs?query={urllib.parse.quote(kw)}"
            resp = requests.get(url, headers=headers, timeout=6)
            if resp.status_code != 200:
                continue
            m = re.search(r"window\.initialData\s*=\s*(\{.*?\});?\s*</script>", resp.text, re.S)
            if not m:
                continue
            data = json.loads(m.group(1))
            ads = data.get("serp", {}).get("ads", {}).get("data", {}).get("ads", [])
            for ad in ads:
                title = ad.get("title", "").strip()
                slug = ad.get("slug", "").strip()
                if not title or not slug:
                    continue
                ts_str = ad.get("timeStamp", "")
                days_ago = parse_relative_days(ts_str)
                if days_ago > max_days + 0.5:
                    continue

                loc = ad.get("location", "Sri Lanka")
                loc_display = f"{loc}, Sri Lanka" if "sri lanka" not in loc.lower() else loc
                company = ad.get("shopName") or "Employer on ikman.lk"
                job_url = f"https://ikman.lk/en/ad/{slug}"
                salary = ad.get("price", "")
                desc = ad.get("description", "") or f"{title} in {loc_display}."

                k = normalize_key(company, title)
                if k in seen:
                    continue
                seen.add(k)

                posted_str = (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%d")
                results.append({
                    "id": f"ik_{ad.get('id', abs(hash(slug)) % 1000000)}",
                    "title": title,
                    "company": company,
                    "location": loc_display,
                    "url": job_url,
                    "posted_date": posted_str,
                    "source": "ikman.lk",
                    "description": desc[:1000],
                    "apply_type": "link",
                    "apply_email": "",
                    "salary": salary,
                    "is_local_match": True,
                })
                if len(results) >= max_count:
                    break
        except Exception as e:
            print(f"ikman fetch error ({kw}): {e}")
    return results


# ============================================================
# SOURCE 4: Remotive (Global Remote + Server-side keyword search)
# ============================================================
def fetch_remotive(kw_list: list, location: str, is_sl: bool, cutoff: datetime, max_count: int) -> list:
    results = []
    seen = set()
    headers = {"User-Agent": USER_AGENT}
    queries = [kw_list[0]] if kw_list else [""]
    if len(kw_list) > 1:
        queries.append(kw_list[1])

    for q in queries:
        if len(results) >= max_count:
            break
        try:
            url = "https://remotive.com/api/remote-jobs"
            if q:
                url += f"?search={urllib.parse.quote(q)}"
            resp = requests.get(url, headers=headers, timeout=6)
            if resp.status_code != 200:
                continue
            data = resp.json().get("jobs", [])
            for item in data:
                pub_date = parse_iso_or_epoch(item.get("publication_date"))
                if pub_date < cutoff:
                    continue

                job_loc = item.get("candidate_required_location") or "Worldwide"
                if not is_worldwide_or_region_compatible(job_loc, location, is_sl):
                    continue

                title = item.get("title", "")
                company = item.get("company_name", "")
                desc = clean_html(item.get("description", ""))
                tags = item.get("tags", [])

                combined = f"{title} {company} {' '.join(tags)} {desc[:600]}"
                if kw_list and not match_keywords(combined, kw_list):
                    continue

                k = normalize_key(company, title)
                if k in seen:
                    continue
                seen.add(k)

                email_m = re.search(r"[\w\.-]+@[\w\.-]+\.\w+", desc)
                apply_email = email_m.group(0) if email_m else ""

                results.append({
                    "id": f"rem_{item.get('id')}",
                    "title": title,
                    "company": company,
                    "location": job_loc,
                    "url": item.get("url", ""),
                    "posted_date": pub_date.strftime("%Y-%m-%d"),
                    "source": "Remotive",
                    "description": desc[:1200],
                    "apply_type": "email" if apply_email else "link",
                    "apply_email": apply_email,
                    "salary": item.get("salary", ""),
                    "is_local_match": is_sri_lanka_location(job_loc),
                })
                if len(results) >= max_count:
                    break
        except Exception as e:
            print(f"Remotive fetch error: {e}")
    return results


# ============================================================
# SOURCE 5: RemoteOK (Global Remote)
# ============================================================
def fetch_remoteok(kw_list: list, location: str, is_sl: bool, cutoff: datetime, max_count: int) -> list:
    results = []
    headers = {"User-Agent": USER_AGENT}
    try:
        resp = requests.get("https://remoteok.com/api", headers=headers, timeout=6)
        if resp.status_code != 200:
            return results
        data = resp.json()
        jobs = [j for j in data if isinstance(j, dict) and j.get("position")]

        for item in jobs:
            epoch = item.get("epoch")
            pub_date = parse_iso_or_epoch(epoch) if epoch else datetime.now(timezone.utc)
            if pub_date < cutoff:
                continue

            job_loc = item.get("location") or "Worldwide"
            if not is_worldwide_or_region_compatible(job_loc, location, is_sl):
                continue

            title = item.get("position", "")
            company = item.get("company", "")
            tags = item.get("tags", []) or []
            desc = clean_html(item.get("description", ""))

            combined = f"{title} {company} {' '.join(tags)} {desc[:500]}"
            if kw_list and not match_keywords(combined, kw_list):
                continue

            email_m = re.search(r"[\w\.-]+@[\w\.-]+\.\w+", desc)
            apply_email = email_m.group(0) if email_m else ""

            sal_min = item.get("salary_min")
            sal_max = item.get("salary_max")
            salary = f"${sal_min:,} - ${sal_max:,}" if sal_min and sal_max else ""

            results.append({
                "id": f"rok_{item.get('id')}",
                "title": title,
                "company": company,
                "location": job_loc,
                "url": item.get("apply_url") or item.get("url") or f"https://remoteok.com/remote-jobs/{item.get('id')}",
                "posted_date": pub_date.strftime("%Y-%m-%d"),
                "source": "RemoteOK",
                "description": desc[:1200],
                "apply_type": "email" if apply_email else "link",
                "apply_email": apply_email,
                "salary": salary,
                "is_local_match": is_sri_lanka_location(job_loc),
            })
            if len(results) >= max_count:
                break
    except Exception as e:
        print(f"RemoteOK fetch error: {e}")
    return results


# ============================================================
# SOURCE 6: Himalayas (Global Remote API with strict geo checks)
# ============================================================
def fetch_himalayas(kw_list: list, location: str, is_sl: bool, cutoff: datetime, max_count: int) -> list:
    results = []
    headers = {"User-Agent": USER_AGENT}
    try:
        resp = requests.get("https://himalayas.app/jobs/api?limit=50", headers=headers, timeout=6)
        if resp.status_code != 200:
            return results
        jobs = resp.json().get("jobs", [])
        for item in jobs:
            pub_date = parse_iso_or_epoch(item.get("pubDate"))
            if pub_date < cutoff:
                continue

            restrictions = item.get("locationRestrictions") or []
            job_loc = ", ".join(restrictions) if restrictions else "Worldwide Remote"
            if not is_worldwide_or_region_compatible(job_loc, location, is_sl):
                continue

            title = item.get("title", "")
            company = item.get("companyName", "")
            cats = item.get("categories") or []
            desc = clean_html(item.get("description") or item.get("excerpt") or "")

            combined = f"{title} {company} {' '.join(cats)} {desc[:500]}"
            if kw_list and not match_keywords(combined, kw_list):
                continue

            email_m = re.search(r"[\w\.-]+@[\w\.-]+\.\w+", desc)
            apply_email = email_m.group(0) if email_m else ""

            min_sal = item.get("minSalary")
            max_sal = item.get("maxSalary")
            curr = item.get("currency") or "USD"
            salary = f"{min_sal:,} - {max_sal:,} {curr}" if min_sal and max_sal else ""

            results.append({
                "id": f"him_{abs(hash(item.get('guid', title))) % 10000000}",
                "title": title,
                "company": company,
                "location": job_loc,
                "url": item.get("applicationLink") or item.get("guid") or "",
                "posted_date": pub_date.strftime("%Y-%m-%d"),
                "source": "Himalayas",
                "description": desc[:1200],
                "apply_type": "email" if apply_email else "link",
                "apply_email": apply_email,
                "salary": salary,
                "is_local_match": is_sri_lanka_location(job_loc),
            })
            if len(results) >= max_count:
                break
    except Exception as e:
        print(f"Himalayas fetch error: {e}")
    return results


# ============================================================
# SOURCE 7: Jobicy (Global Remote)
# ============================================================
def fetch_jobicy(kw_list: list, location: str, is_sl: bool, cutoff: datetime, max_count: int) -> list:
    results = []
    headers = {"User-Agent": USER_AGENT}
    try:
        url = "https://jobicy.com/api/v2/remote-jobs?count=50"
        if kw_list:
            # Jobicy supports tag parameter for single keyword
            first_word = kw_list[0].split()[0]
            if len(first_word) >= 2:
                url += f"&tag={urllib.parse.quote(first_word)}"
        resp = requests.get(url, headers=headers, timeout=6)
        if resp.status_code != 200:
            return results
        data = resp.json().get("jobs", [])
        for item in data:
            pub_date = parse_iso_or_epoch(item.get("pubDate"))
            if pub_date < cutoff:
                continue

            job_loc = item.get("jobGeo") or "Worldwide"
            if not is_worldwide_or_region_compatible(job_loc, location, is_sl):
                continue

            title = item.get("jobTitle", "")
            company = item.get("companyName", "")
            desc = clean_html(item.get("jobDescription") or item.get("jobExcerpt") or "")

            combined = f"{title} {company} {desc[:600]}"
            if kw_list and not match_keywords(combined, kw_list):
                continue

            email_m = re.search(r"[\w\.-]+@[\w\.-]+\.\w+", desc)
            apply_email = email_m.group(0) if email_m else ""

            sal_min = item.get("annualSalaryMin", "")
            sal_max = item.get("annualSalaryMax", "")
            sal_cur = item.get("salaryCurrency", "")
            salary = f"{sal_min} - {sal_max} {sal_cur}".strip(" -") if sal_min or sal_max else ""

            results.append({
                "id": f"jobicy_{item.get('id')}",
                "title": title,
                "company": company,
                "location": job_loc,
                "url": item.get("url", ""),
                "posted_date": pub_date.strftime("%Y-%m-%d"),
                "source": "Jobicy",
                "description": desc[:1200],
                "apply_type": "email" if apply_email else "link",
                "apply_email": apply_email,
                "salary": salary,
                "is_local_match": is_sri_lanka_location(job_loc),
            })
            if len(results) >= max_count:
                break
    except Exception as e:
        print(f"Jobicy fetch error: {e}")
    return results


# ============================================================
# SOURCE 8: WeWorkRemotely RSS
# ============================================================
def fetch_weworkremotely(kw_list: list, location: str, is_sl: bool, cutoff: datetime, max_count: int) -> list:
    results = []
    headers = {"User-Agent": USER_AGENT}
    feeds = [
        "https://weworkremotely.com/remote-jobs.rss",
    ]
    for feed in feeds:
        try:
            resp = requests.get(feed, headers=headers, timeout=6)
            if resp.status_code != 200:
                continue
            root = ET.fromstring(resp.content)
            for it in root.findall(".//item"):
                pub_date = parse_iso_or_epoch(it.findtext("pubDate", ""))
                if pub_date < cutoff:
                    continue

                region = it.findtext("region", "") or "Worldwide Remote"
                if not is_worldwide_or_region_compatible(region, location, is_sl):
                    continue

                raw_title = it.findtext("title", "")
                if ":" in raw_title:
                    comp, title = [p.strip() for p in raw_title.split(":", 1)]
                else:
                    comp, title = "Company", raw_title.strip()

                desc = clean_html(it.findtext("description", ""))
                combined = f"{title} {comp} {desc[:500]}"
                if kw_list and not match_keywords(combined, kw_list):
                    continue

                email_m = re.search(r"[\w\.-]+@[\w\.-]+\.\w+", desc)
                apply_email = email_m.group(0) if email_m else ""

                results.append({
                    "id": f"wwr_{abs(hash(it.findtext('link', title))) % 10000000}",
                    "title": title,
                    "company": comp,
                    "location": region,
                    "url": it.findtext("link", ""),
                    "posted_date": pub_date.strftime("%Y-%m-%d"),
                    "source": "WeWorkRemotely",
                    "description": desc[:1200],
                    "apply_type": "email" if apply_email else "link",
                    "apply_email": apply_email,
                    "salary": "",
                    "is_local_match": is_sri_lanka_location(region),
                })
                if len(results) >= max_count:
                    break
        except Exception as e:
            print(f"WWR fetch error: {e}")
    return results


# ============================================================
# SOURCE 9: Arbeitnow (Global / EU / Remote)
# ============================================================
def fetch_arbeitnow(kw_list: list, location: str, is_sl: bool, cutoff: datetime, max_count: int) -> list:
    results = []
    headers = {"User-Agent": USER_AGENT}
    try:
        resp = requests.get("https://www.arbeitnow.com/api/job-board-api", headers=headers, timeout=6)
        if resp.status_code != 200:
            return results
        data = resp.json().get("data", [])
        for item in data:
            created_at = item.get("created_at")
            pub_date = parse_iso_or_epoch(created_at) if created_at else datetime.now(timezone.utc)
            if pub_date < cutoff:
                continue

            job_loc = item.get("location") or ("Remote" if item.get("remote") else "Europe")
            if is_sl:
                # Only include Arbeitnow if explicitly remote + worldwide or Sri Lanka
                if not item.get("remote") and not is_sri_lanka_location(job_loc):
                    continue
                if not is_worldwide_or_region_compatible("Remote" if item.get("remote") else job_loc, location, is_sl):
                    continue
            elif not is_remote_only_location(location):
                if location.lower() not in job_loc.lower() and not item.get("remote"):
                    continue

            title = item.get("title", "")
            company = item.get("company_name", "")
            desc = clean_html(item.get("description", ""))
            tags = item.get("tags", [])

            combined = f"{title} {company} {' '.join(tags)} {desc[:500]}"
            if kw_list and not match_keywords(combined, kw_list):
                continue

            email_m = re.search(r"[\w\.-]+@[\w\.-]+\.\w+", desc)
            apply_email = email_m.group(0) if email_m else ""

            results.append({
                "id": f"arb_{item.get('slug', int(time.time()))}",
                "title": title,
                "company": company,
                "location": f"{job_loc} (Remote)" if item.get("remote") and "remote" not in job_loc.lower() else job_loc,
                "url": item.get("url", ""),
                "posted_date": pub_date.strftime("%Y-%m-%d"),
                "source": "Arbeitnow",
                "description": desc[:1200],
                "apply_type": "email" if apply_email else "link",
                "apply_email": apply_email,
                "salary": "",
                "is_local_match": is_sri_lanka_location(job_loc),
            })
            if len(results) >= max_count:
                break
    except Exception as e:
        print(f"Arbeitnow fetch error: {e}")
    return results


def build_portal_links(kw_list: list, location: str, max_days: int) -> list:
    primary_kw = kw_list[0] if kw_list else "Software Engineer"
    or_kw = " OR ".join(kw_list[:3]) if kw_list else "Software Engineer"
    loc = location.strip() if location and location.strip() else "Remote"

    if max_days <= 1:
        f_tpr = "r86400"
    elif max_days <= 3:
        f_tpr = "r259200"
    elif max_days <= 7:
        f_tpr = "r604800"
    else:
        f_tpr = "r2592000"

    li_params = {"keywords": or_kw, "location": loc, "f_TPR": f_tpr}
    if is_remote_only_location(loc):
        li_params["f_WT"] = "2"
    li_url = f"https://www.linkedin.com/jobs/search/?{urllib.parse.urlencode(li_params)}"

    links = [
        {"name": "LinkedIn Jobs", "url": li_url, "icon": "fa-brands fa-linkedin", "color": "blue"}
    ]

    if is_sri_lanka_location(loc):
        links.extend([
            {
                "name": "Rooster.jobs (LK)",
                "url": f"https://rooster.jobs/?search={urllib.parse.quote(primary_kw)}",
                "icon": "fa-solid fa-feather-pointed",
                "color": "emerald",
            },
            {
                "name": "TopJobs.lk",
                "url": "https://www.topjobs.lk/applicant/vacancybyfunctionalarea.jsp?FA=SDQ",
                "icon": "fa-solid fa-briefcase",
                "color": "amber",
            },
            {
                "name": "XpressJobs.lk",
                "url": f"https://xpress.jobs/jobs?search={urllib.parse.quote(primary_kw)}",
                "icon": "fa-solid fa-bolt",
                "color": "violet",
            },
        ])
    return links


def search_all_jobs(
    keywords,
    location: str = "Sri Lanka",
    date_filter: str = "past_week",
    max_count: int = 50,
    include_remote: bool = True,
    applied_urls: set = None,
    applied_keys: set = None,
) -> dict:
    """
    Stateless, parallel multi-source job search supporting Sri Lanka + Global/Remote.
    Deduplicates against user-provided applied_urls and applied_keys (from browser localStorage).
    """
    days_map = {
        "past_24h": 1,
        "past_3d": 3,
        "past_week": 7,
        "past_month": 30,
    }
    max_days = days_map.get(date_filter, 7)
    cutoff = datetime.now(timezone.utc) - timedelta(days=max_days)

    # Normalize keywords (accept list or comma/semicolon-separated string)
    if isinstance(keywords, list):
        kw_list = [str(k).strip() for k in keywords if str(k).strip()]
    else:
        kw_raw = str(keywords or "").replace(";", ",").replace("|", ",").split(",")
        kw_list = [k.strip() for k in kw_raw if k.strip()]

    loc_clean = (location or "").strip() or "Remote"
    is_sl = is_sri_lanka_location(loc_clean)
    is_remote_req = is_remote_only_location(loc_clean)

    applied_urls = {normalize_url(u) for u in (applied_urls or set()) if u}
    applied_keys = {str(k).strip().lower() for k in (applied_keys or set()) if k}

    per_source_target = max(15, min(30, max_count))

    # Build concurrent tasks based on location intent
    tasks = {}
    with ThreadPoolExecutor(max_workers=8) as executor:
        # Always query LinkedIn with the exact user location & keywords!
        tasks[executor.submit(fetch_linkedin, kw_list, loc_clean, max_days, per_source_target)] = "LinkedIn"

        if is_sl:
            # Sri Lanka dedicated job portals!
            tasks[executor.submit(fetch_topjobs, kw_list, loc_clean, cutoff, per_source_target)] = "TopJobs.lk"
            tasks[executor.submit(fetch_ikman, kw_list, max_days, 12)] = "ikman.lk"

            # Optional Worldwide/APAC Remote jobs compatible with Sri Lanka
            if include_remote:
                tasks[executor.submit(fetch_remotive, kw_list, loc_clean, True, cutoff, 15)] = "Remotive"
                tasks[executor.submit(fetch_remoteok, kw_list, loc_clean, True, cutoff, 15)] = "RemoteOK"
                tasks[executor.submit(fetch_himalayas, kw_list, loc_clean, True, cutoff, 15)] = "Himalayas"
                tasks[executor.submit(fetch_jobicy, kw_list, loc_clean, True, cutoff, 10)] = "Jobicy"
        else:
            # Global / Remote / Other Country
            tasks[executor.submit(fetch_remotive, kw_list, loc_clean, False, cutoff, per_source_target)] = "Remotive"
            tasks[executor.submit(fetch_remoteok, kw_list, loc_clean, False, cutoff, per_source_target)] = "RemoteOK"
            tasks[executor.submit(fetch_himalayas, kw_list, loc_clean, False, cutoff, per_source_target)] = "Himalayas"
            tasks[executor.submit(fetch_jobicy, kw_list, loc_clean, False, cutoff, 15)] = "Jobicy"
            tasks[executor.submit(fetch_weworkremotely, kw_list, loc_clean, False, cutoff, 15)] = "WeWorkRemotely"
            tasks[executor.submit(fetch_arbeitnow, kw_list, loc_clean, False, cutoff, 15)] = "Arbeitnow"

        combined_raw = []
        for future in as_completed(tasks, timeout=9):
            try:
                res = future.result(timeout=1)
                if res:
                    combined_raw.extend(res)
            except Exception as e:
                src = tasks.get(future, "unknown")
                print(f"Source {src} failed/timed out: {e}")

    # Deduplicate against user's already-applied jobs AND within this batch
    filtered = []
    seen = set()
    skipped_count = 0
    source_counts = {}

    # Sort raw results so local Sri Lanka matches come before remote fallback when Sri Lanka is targeted
    if is_sl:
        combined_raw.sort(key=lambda x: (1 if x.get("is_local_match") else 0, x.get("posted_date", "")), reverse=True)
    else:
        combined_raw.sort(key=lambda x: x.get("posted_date", ""), reverse=True)

    for j in combined_raw:
        n_url = normalize_url(j.get("url", ""))
        n_key = normalize_key(j.get("company", ""), j.get("title", ""))

        if (n_url and n_url in applied_urls) or (n_key in applied_keys):
            skipped_count += 1
            continue

        if n_key in seen or (n_url and n_url in seen):
            continue
        seen.add(n_key)
        if n_url:
            seen.add(n_url)

        src = j.get("source", "Web")
        source_counts[src] = source_counts.get(src, 0) + 1
        filtered.append(j)
        if len(filtered) >= max_count:
            break

    portal_links = build_portal_links(kw_list, loc_clean, max_days)

    return {
        "jobs": filtered,
        "total_fetched": len(combined_raw),
        "shown_count": len(filtered),
        "skipped_already_applied": skipped_count,
        "source_counts": source_counts,
        "date_filter": date_filter,
        "max_days": max_days,
        "is_sri_lanka": is_sl,
        "portal_links": portal_links,
        "linkedin_search_url": portal_links[0]["url"],
    }
