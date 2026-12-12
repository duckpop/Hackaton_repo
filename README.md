# еШалтер (AJ HACK 2026)

One text box for citizens: issues (water, electricity, municipal) and document requests (municipality, utilities, МВР) are understood, located, routed and tracked. See `PLAN.md` and `SOLUTION.md`.

## Run locally
```bash
cp .env.example .env   # fill VEZILKA_BASE_URL and VEZILKA_API_KEY
docker compose -f docker-compose.yml -f docker-compose.local.yml up --build
```
Citizen window: http://localhost:8000/ · Institution window: http://localhost:8000/institucija

Reset demo data: stop the app and delete `.stack-data/`.

## Layout
- `app/pipeline.py`: understanding, location, routing, duplicate grouping, priority
- `app/main.py`: API and the access rules for each institution
- `app/catalogue.py`: institutions, demo citizens, request types
- `app/geo.py` + `app/data/`: municipalities, places, streets and house numbers for all of North Macedonia (© OpenStreetMap contributors, ODbL); rebuild with `python3 scripts/build_osm_data.py <cache-dir>`
- `app/landmarks.py`: landmarks through OpenStreetMap Nominatim (name only, cached, at most 1 request per second)
- `app/static/`: the two windows; `app/templates/`: МВР demo forms
