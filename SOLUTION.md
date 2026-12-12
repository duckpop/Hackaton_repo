# еШалтер: one front door for citizen issues and document requests

## 1. Idea
Citizens must know which institution handles what. With еШалтер they write or speak a problem or request in their own words; the system works out what, where and who is responsible, routes it and tracks the answer.

## 2. Goal
A pilot for all 80 municipalities of North Macedonia and four kinds of institution (water utilities, EVN, municipalities, МВР):
- **Issues** go to the responsible institution; duplicates become one incident with an explained priority.
- **МВР forms** are answered instantly; **personal documents** by an employee.

## 3. Data
- OpenStreetMap (ODbL, via Overpass): 80 municipality boundaries, 2,000 settlements, 3,450 streets, 14,000 house numbers. Landmarks: Nominatim, by name only.
- Demo data only; no real personal data.

## 4. Models (VEZILKA gateway)
- **qwen3-embedding-0.6b:** classifies and groups duplicates.
- **gliner-ner:** locations, dates, durations.
- **qwen4-5:** street, house number (also in words or „бб“) and landmark; classifies only when embeddings are unsure.
- **whisper:** speech to text, stops after 2 s of silence.
- **omnivoice:** Macedonian read-back (browser voice as fallback).

## 5. How it works
FastAPI, Uvicorn, httpx, SQLite and Leaflet, in Docker on RepoRun.
1. Classify each clause.
2. Locate it: address, street or landmark in the text, then a named place, the map pin, the account address.
3. Route by the municipality of that point.
4. Merge an issue with an open incident when meaning, distance (≤ 1.5 km) and time (≤ 48 h) match. Own repeats are blocked.
5. Priority is the number of distinct citizens reporting it.

**Citizen window (`/`):** write or speak, see answers; sort, filter, delete finished items. A voice account beeps, listens and reads the text back. Citizens can also send a report without following it: it expects no reply and stays out of their list.

**Institution window (`/institucija`):** sort by priority or age, 10/50/100 per page, filter by municipality. Each sees only its own scope.

**Trustworthy AI:** a person answers every personal request, locations are rounded to ~100 m, every priority is explained.

## 6. Links
- App: https://team29--ajhak.reporun.finki.net.mk/ (citizens) · https://team29--ajhak.reporun.finki.net.mk/institucija (institutions); pick a demo account.
- Code: https://github.com/duckpop/Hackaton_repo
- This report: https://github.com/duckpop/Hackaton_repo/blob/main/SOLUTION.md

## 7. Next steps
1. **eID verification** at sign-up.
2. **Notifications and SMS.**
3. **OCR check** of attached documents.
4. **Qwen Guard** to rate the severity of police reports.
5. **Multilingual support:** Albanian, Turkish, Romani, Serbian, English.
