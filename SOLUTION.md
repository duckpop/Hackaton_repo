# еШалтер: one front door for citizen issues and document requests

## 1. Idea
Citizens today must know which institution handles what. еШалтер is one text box: the citizen writes or speaks the problem or request in their own words (Macedonian, Cyrillic or Latin); the system works out what, where and who is responsible, routes it and tracks the answer.

## 2. Goal
A working pilot for all 80 municipalities of North Macedonia with 4 kinds of institution (water utilities, electricity distributor, municipalities, МВР):
- **Issues** go to the responsible institution; duplicates become one incident with an explained priority.
- **General documents** (МВР forms) are answered instantly.
- **Personal documents** go to the institution's inbox; an employee answers and uploads the document.

## 3. Data
- From OpenStreetMap (ODbL), via the Overpass API: boundaries of all 80 municipalities, 2,000 settlements, 3,450 streets, 14,000 house numbers, stored in the app. Landmarks („кај студентскиот дом“) are looked up in Nominatim by name only, never the citizen's text.
- Demo accounts, reports and form templates written by the team; no real personal data.

## 4. Models (VEZILKA LiteLLM gateway)
- **gliner-ner:** extracts locations, streets, dates and durations.
- **qwen3-embedding-0.6b:** classifies clause by clause, place names removed, and groups duplicates.
- **whisper:** speech to text; recording stops after 2 s of silence.
- **omnivoice:** Macedonian read-back; while the gateway returns no audio, the closest browser voice (Macedonian, Serbian, Bulgarian…) reads it.
- **qwen4-5** (thinking off): reads the street, house number (also in words, or „бб“) and landmark for fuzzy matching against OSM; classifies only when embeddings are unsure.

## 5. How it is built
FastAPI, Uvicorn, httpx and SQLite; plain HTML/JS with Leaflet; one Docker Compose service on RepoRun. Per message:
1. Find entities and the address (GLiNER, Qwen4), then classify.
2. Find the location: an address, street or landmark in the text, then a settlement or municipality, the map pin, the account address. The map shows it while typing: an address as a pin, a whole street highlighted.
3. Route by the municipality of the point.
4. For issues, merge with an open incident when meaning (similarity ≥ 0.60, place words removed), distance (≤ 1.5 km) and time (≤ 48 h) all match. No account can repeat its own report or request; at most 5 messages per 10 minutes.
5. Priority is the number of distinct citizens reporting it (2 = medium, 5 = high, 10 = critical).

**Two windows** (dark/light mode, Macedonian time, 24-hour clock):
- **Citizen window (`/`):** write or speak a message; sort, filter and page through own reports and answers; delete finished ones.
- **Institution window (`/institucija`):** sort by priority or age, 10/50/100 per page; country-wide institutions filter by municipality. Strict scopes:
  - Water utilities see water issues in their area (Skopje's for the city, elsewhere each municipality's ЈКП); EVN sees electricity country-wide.
  - A municipality sees municipal and water issues inside its borders, acting only on municipal ones.
  - Personal requests and reporter names are visible only to the responsible institution; with several institutions in one message, each sees only its part.

**Voice account** for blind users: a beep, listening, then the text read back.

**Hidden reports:** a checkbox sends a report that expects no reply and never appears in the citizen's list. Domestic violence goes only to МВР: always urgent, never merged, never shown to the municipality; the app shows 112 and 192.

**Trustworthy AI:**
- A person answers every personal request.
- Locations are stored rounded to about 100 m, except an exact address the citizen wrote.
- Every priority is explained, and every report shows which method classified it.

## 6. Links
- App: https://team29--ajhak.reporun.finki.net.mk/ (citizens) · https://team29--ajhak.reporun.finki.net.mk/institucija (institutions). Demo login: pick an account.
- Code: https://github.com/duckpop/Hackaton_repo
- This report: https://github.com/duckpop/Hackaton_repo/blob/main/SOLUTION.md

## 7. Next steps
1. **eID verification** at sign-up: one real citizen per account.
2. **Notifications and SMS** when an institution answers or changes the status.
3. **OCR check (dots.mOCR / PaddleOCR)** flags a wrong document an institution attaches before it is sent.
4. **Qwen Guard** rates the severity of police (МВР) reports.
5. **Multilingual support:** Albanian, Turkish, Romani, Serbian and English, in the interface and the classifier.
