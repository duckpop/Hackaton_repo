# Plan: one front door for citizen requests and issues

**Scope of the proof of concept:** 4 institutions: water utility, electricity distributor (EVN), municipality, and МВР (Ministry of Interior, templates only). No pre-filling of forms.

1. **Dummy data.** Create the 4 institutions, a small document catalogue, a few dummy citizens with clearly fake ID numbers (EMBG), and sample issue reports.
   - *General documents:* МВР forms for ID cards and passports.
   - *Personal documents:* water or electricity connection, personal data from the municipality.
   - *Public data:* municipality boundaries from OpenStreetMap, population per municipality from the State Statistical Office.
2. **One input.** A single text box plus a map pin, behind a mock login. Location priority: pin, then browser location, then IP (only to choose where the map opens).
3. **Understand the message.**
   - GLiNER extracts the location, service and time.
   - Qwen3 Embedding compares the message with short category descriptions to decide two things: *issue or document request*, and *which institution*.
   - Qwen4 is called only when the top two categories are too close to call.
4. **Route.** Find which municipality the location falls in, then look up that municipality's water utility and office. Electricity has one national distributor.
5. **Issues.** Group reports into incidents using meaning, distance and time together. Priority comes from the number of reports, how recent they are and the municipality's population. Each institution gets a dashboard with a map.
6. **Documents.**
   - *General:* answered instantly with the stored form and instructions.
   - *Personal:* sent to the institution's inbox, where an employee uploads the document by hand. Status: sent → in review → needs more info → done / rejected. The citizen sees the status in the app.
7. **Mixed messages.** A message such as "moving into a new apartment" becomes one bundle with two parts: *ready now* and *pending*.
8. **Stack on RepoRun.**
   - Services: `web` (front end with a Leaflet map), `api` (Python FastAPI), `db` (Postgres with pgvector).
   - Models are called through the VEZILKA LiteLLM gateway.
   - The API key goes in RepoRun's environment values, never in Git.
9. **Two windows and who sees what.**
   - *Citizen window:* the text box and map pin, then a list of the citizen's own issues and requests with their status and the institution's response or uploaded document.
   - *Institution window:* one login per institution, showing only what belongs to it:

     | Institution | Issues | Document requests |
     |---|---|---|
     | Water utility | water issues in the municipalities it serves | only the ones sent to it |
     | Electricity (EVN) | electricity issues, whole country | only the ones sent to it |
     | Municipality | municipal and water issues inside its own borders (acts on municipal ones, can only view water ones); electricity (EVN) is not under the municipality | only the ones sent to it |
     | МВР | domestic violence reports only (always urgent, never merged) | none (templates answered instantly) |

   - Municipalities never see each other's issues or requests.
   - A personal document request is visible only to the citizen and the institution it was sent to.
   - When an institution views another institution's issue, the reporter's name is hidden.
   - Location: ask for consent, store only the municipality and a rounded point.
10. **Hand-in by 22:00.**
    - A live demo with two windows, citizen and institution, completing a request end to end.
    - SOLUTION.md naming every model, library and dataset used.
