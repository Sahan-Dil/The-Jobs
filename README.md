# ⚡ JobHunter & Auto-Applier (Sri Lanka + Global • Vercel Serverless)

A multi-user, serverless, zero-database job hunting & application assistant. Every user's profile, CV PDF, search filters, and applied jobs tracker are stored **100% privately in their own browser (`localStorage` + IndexedDB)**.

---

## 🌟 Key Features

1. **Sri Lanka + Global Job Search**:
   - **Sri Lanka Focus**: Searches **LinkedIn (Sri Lanka)**, **TopJobs.lk**, and **ikman.lk**, plus quick-launch pre-filtered links for **Rooster.jobs** and **XpressJobs.lk**.
   - **Global / Remote**: Searches **LinkedIn**, **Remotive**, **RemoteOK**, **Himalayas**, **Jobicy**, **WeWorkRemotely**, and **Arbeitnow**.
   - **Interactive Keyword Tag Builder**: Add/remove any custom keywords, press Enter or click `+ Add`, or toggle quick presets.
   - **Date & Limit Filters**: Past 24h, Past 3 Days, Last Week, Past Month, configurable Max Count (up to 100), and automatic hiding of already-applied jobs.

2. **Private Browser Storage (Multi-User Safe)**:
   - Zero server database & zero server disk writes (ideal for Vercel Serverless).
   - Upload your **CV PDF** — parsed statelessly in memory to auto-extract skills, email, phone, GitHub, and LinkedIn, while your PDF file stays inside your own browser's IndexedDB.
   - Export/Import JSON backup anytime.

3. **Pre-Apply Verification & Markdown Export**:
   - Generates a tailored cover letter/email pitch & LinkedIn DM for every job based on your browser profile.
   - 1-click copy for Name, Email, GitHub, LinkedIn, Pitch, and LinkedIn DM.
   - Export your entire applied history anytime as **`applied_jobs.md`**.

---

## 🚀 Deploy to Vercel

### Option A: Deploy via Vercel CLI
```bash
cd D:\Projects\JOB
npx vercel --prod
```

### Option B: Deploy via GitHub + Vercel Dashboard
1. Push `D:\Projects\JOB` to a GitHub repository (`.gitignore` already ignores `venv/`, `data/`, and local files).
2. Go to [vercel.com/new](https://vercel.com/new) and import your repository.
3. Click **Deploy** — Vercel automatically detects `vercel.json`, `api/index.py`, and `requirements.txt`.

---

## 💻 Run Locally

Double-click **`run.bat`** or run in PowerShell:
```powershell
cd D:\Projects\JOB
.\venv\Scripts\python app.py
```
Then open **[http://127.0.0.1:8000](http://127.0.0.1:8000)**.

---

## 📁 Project Structure
```text
D:\Projects\JOB\
├── api/
│   └── index.py         # Vercel Serverless ASGI entry point
├── app.py               # Stateless FastAPI backend (zero disk writes)
├── job_fetcher.py       # Parallel multi-source fetcher (LinkedIn, TopJobs.lk, ikman.lk, Remotive, RemoteOK, Himalayas, Jobicy, WWR, Arbeitnow)
├── matcher.py           # CV field/skill extractor & tailored cover letter generator
├── templates/
│   └── index.html       # Multi-user Tailwind + Alpine.js frontend (localStorage + IndexedDB)
├── vercel.json          # Vercel Python Serverless configuration
├── .vercelignore        # Excludes local venv & data files from deployment
├── requirements.txt     # Python dependencies
└── run.bat              # Local Windows launcher
```
