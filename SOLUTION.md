# SOLUTION.md

**Тим / Team:** [ВПИШЕТЕ ИМЕ НА ТИМОТ]
**Членови / Members:** [ВПИШЕТЕ ГИ ИМИЊАТА]
**Тема и предизвик / Theme and challenge:** 4. Јавна администрација: еШалтер, едно место за проблеми и документи

## 1. Идеја / Idea
Citizens must know which institution handles what. In еШалтер they just write or speak a problem or document request; the system finds what, where and who is responsible, routes it and tracks the answer.

## 2. Цел / Goal
A pilot for all 80 municipalities and four kinds of institution (water utilities, EVN, municipalities, МВР). It works when a message reaches the right institution at the right address, street or landmark; one problem from many citizens becomes one incident whose priority rises; МВР forms are answered instantly and personal requests by an employee.

## 3. Податоци / Data
- OpenStreetMap (ODbL, via Overpass): municipalities, settlements, streets, house numbers. Landmarks: Nominatim, by name only.
- Demo data only.

## 4. Модели / Models (VEZILKA)
- **qwen3-embedding-0.6b:** classifies and groups duplicates.
- **gliner-ner:** locations, dates, durations.
- **qwen4-5:** street, house number and landmark; classifies when embeddings are unsure.
- **whisper:** speech to text.
- **omnivoice:** Macedonian read-back (browser voice as fallback).

## 5. Како е направено / How it is built
FastAPI, httpx, SQLite and Leaflet, in Docker on RepoRun. Per message: classify; locate (text, then map pin, then account address); route by municipality; merge with an open incident when meaning, distance and time match. Priority is the number of distinct citizens.

Citizens write or speak and follow answers (or choose not to); a voice account reads the text back. Institutions sort, filter by municipality and see only their own scope.

## 6. Линк до решението / Link to the solution
- **Апликација или сервис / App or service:** https://team29--ajhak.reporun.finki.net.mk/ (citizens) · https://team29--ajhak.reporun.finki.net.mk/institucija (institutions)
- **Како да се проба / How to try it:** pick a demo account in the top menu (no password).
  1. As „Ана Петровска“, send „Дупка кај студентскиот дом Гоце Делчев“ or „Нема вода на Партизанска 23“.
  2. In „Прозорец за институции“ pick „Општина Карпош“ or „ЈП Водовод и канализација – Скопје“.
  3. „Стојан Митревски“ is the voice account: press the microphone and speak.
- **Код (опционално) / Code (optional):** https://github.com/duckpop/Hackaton_repo

## 7. Што следува во недела / Next steps for Sunday
eID at sign-up, SMS notifications, OCR check of attached documents, Qwen Guard for police-report severity, and multilingual support.
