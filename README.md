# SafeRoute: AI-Powered Pedestrian Safety Intelligence

Upload a street photo, let AI classify the hazard, see risk on a map, and get safer walking routes.
Authorities get a dashboard of recurring problems and inspection priorities.

| Layer | Tech |
|---|---|
| Frontend | React 18, Tailwind CSS, Leaflet + leaflet.heat, Vite |
| Backend | Python, FastAPI, SQLAlchemy |
| Vision | YOLO (ultralytics, optional) with an OpenCV fallback |
| Maps / routing | OpenStreetMap tiles, OSRM walking routes |
| Database | SQLite by default; PostgreSQL + PostGIS via `docker-compose` |

## Quick start (no Node needed, the built frontend is included)

```bash
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --port 8000
```
Open http://localhost:8000. Demo hazard reports (synthetic, `source=seed`) are created on first run.
Remove them with `python -m app.seed --reset`. API docs: http://localhost:8000/docs.

### Frontend development
```bash
cd frontend && npm install
npm run dev        # http://localhost:5173, proxies /api to :8000
npm run build      # outputs frontend/dist, which FastAPI serves
```

### PostgreSQL + PostGIS
```bash
docker compose up -d db
export DATABASE_URL=postgresql+psycopg2://saferoute:saferoute@localhost:5432/saferoute
uvicorn app.main:app --port 8000
```
The PostGIS extension is enabled automatically. Current proximity maths runs in Python after a
bounding-box SQL pre-filter (indexed on lat/lng), so PostGIS is ready for a later move to
`ST_DWithin` queries but is not yet required for any feature.

### Real YOLO detection
```bash
pip install -r backend/requirements-yolo.txt
export YOLO_WEIGHTS=/path/to/road_hazard_model.pt   # classes like pothole, crack, drain, ...
```
Class names are mapped onto SafeRoute hazard types (`pothole`, `broken_footpath`, `open_drain`,
`streetlight_issue`, `obstruction`). Without weights, an OpenCV heuristic is used. It is a
demo-grade detector (dark round blobs become potholes, dense crack-like edges become broken
footpath); low-confidence results are flagged and the user confirms the type. Train/fine-tune
on public road-damage datasets for real accuracy.

## How the safer route works
1. OSRM returns several walking alternatives (plus detour variants when it returns fewer).
2. Each unresolved hazard within 30 m of a route adds risk = type weight x severity x profile
   multiplier x proximity fall-off. Profiles: standard, wheelchair, elderly, night.
3. `safety_score = 100 * exp(-risk / 12)`. The recommended route minimises
   `minutes + 1.5 x risk`, so a modest detour is chosen only when it avoids real hazards.

## Configuration (environment variables)
`DATABASE_URL`, `YOLO_WEIGHTS`, `OSRM_URL`, `OSRM_PROFILE`, `HAZARD_RADIUS_M`,
`DEFAULT_LAT`, `DEFAULT_LNG` (map centre), `UPLOAD_DIR`.
The default router is the public `routing.openstreetmap.de` foot server (fair-use, no SLA).
For production, self-host OSRM with the foot profile and set `OSRM_URL` and `OSRM_PROFILE=foot`.
If no router is reachable the API returns clearly flagged approximate straight-line options so
the demo still works.

## API
`GET /api/config` `GET /api/reports` `POST /api/reports` (multipart: image, lat, lng, hazard_type?, severity?, description?)
`PATCH /api/reports/{id}` `POST /api/detect` `GET /api/heatmap` `POST /api/route` `GET /api/dashboard`

## Tests
```bash
cd backend && pytest -q      # 13 tests: geometry, scoring, detector, API, routing fallback
```
Sample images for upload testing are in `sample_images/` (synthetic).

## Known limitations
- No authentication: the dashboard status changes are open. Add auth before any real deployment.
- Uploaded photos are stored on local disk; EXIF GPS is not read (location is picked on the map).
- No spam/duplicate-report merging or abuse moderation yet.
- Safety scoring uses only reported hazards. It is not a measure of crime or personal safety.
