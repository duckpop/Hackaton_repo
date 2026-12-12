# Шалтер: one front door for citizen issues and document requests

## 1. Idea
Citizens today must know which institution handles what, and apply on each portal one by one. Шалтер is one text box: the citizen writes the problem or request in their own words (Macedonian, Cyrillic or Latin), and the system works out what it is, where it is, and which institution is responsible, then routes it and tracks the answer.

## 2. Goal
A working pilot for Skopje's 10 municipalities with 4 institutions (water utility, electricity distributor, municipality, МВР):
- **Issues** are routed to the responsible institution, duplicates are grouped into one incident, and each incident gets an explained priority.
- **General documents** (МВР forms) are answered instantly.
- **Personal documents** go to the institution's inbox, where an employee answers and uploads the document.

## 3. Data
- Municipality boundaries and about 1,500 named streets of the City of Skopje from OpenStreetMap (ODbL), stored in the app so that citizens' text is never sent to an outside geocoder.
- Demo citizens (with fictional phone numbers and addresses), institutions, reports and form templates written by the team. No real personal data is used.

## 4. Models (VEZILKA LiteLLM gateway)
- **gliner-ner:** extracts locations, streets, dates and durations.
- **qwen3-embedding-0.6b:** decides the request type first, clause by clause, with place names removed. It also groups duplicate reports.
- **qwen4-5** (thinking off): the last resort, only when the embeddings are unsure, for example several requests in one sentence. On our test set, 18 of 23 messages never reach it.

## 5. How it is built
FastAPI + SQLite, plain HTML/JS with Leaflet, one Docker Compose service on RepoRun. The pipeline per message:
1. Find the entities (GLiNER).
2. Classify the message (embeddings, with Qwen4 only when unsure).
3. Find the location, in this order: a street named in the text, a municipality or neighbourhood named in the text, the map pin, then the address on the citizen's account (demo accounts have a phone number and home address).
4. Look up the municipality from the point.
5. Route to the responsible institution.
6. For issues, merge with an open incident when meaning (embedding similarity ≥ 0.55), distance (≤ 1.5 km) and time (≤ 48 h) all match.
7. Priority is the number of distinct citizens reporting the same problem. Thirty messages become one entry whose priority was raised thirty times (2 = medium, 5 = high, 10 = critical).

**Two windows:**
- **Citizen window (`/`):** write a message, see status and answers.
- **Institution window (`/institucija`):** strict scopes.
  - Water and electricity see only their own category.
  - A municipality sees municipal and water issues inside its borders, but acts only on municipal ones. Electricity (EVN) is a separate national company, so municipalities don't see it.
  - Personal requests are visible only to the institution they were sent to.
  - Reporter names are hidden from institutions that are not responsible.
  - When one message covers several institutions, each sees only its own part.

**Hidden reports:** a checkbox sends a report that expects no reply and never appears in the citizen's own list, for cases like domestic violence or "just letting you know". Domestic violence goes only to МВР: it is always urgent, never merged with other reports, and never shown to the municipality. The app shows 112 and 192.

**Trustworthy AI:**
- A person answers every personal request.
- Locations are stored rounded to about 100 m.
- Each priority comes with an explanation, and every report shows which method classified it.

## 6. Link
https://team29--ajhak.reporun.finki.net.mk/ (citizens) · https://team29--ajhak.reporun.finki.net.mk/institucija (institutions). Demo login: pick a citizen or an institution from the dropdown, no password.

## 7. Next steps
- Pre-filled forms.
- Voice input (Moonshine, Macedonian).
- OCR check of uploaded documents (dots.mOCR).
- eID login.
- Connectors to edokumenti.mk and the institutions' own systems.
- More municipalities.
