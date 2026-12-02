"""SafeRoute API: hazard reports, AI detection, safer walking routes, civic dashboard."""
from __future__ import annotations

import io
import uuid
from collections import Counter, defaultdict
from contextlib import asynccontextmanager
from typing import List, Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from . import config, detector, geo, routing
from .db import Report, get_db, init_db
from .seed import seed

MAX_UPLOAD = 8 * 1024 * 1024


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    seed()  # demo data on first run only
    yield


app = FastAPI(title="SafeRoute API", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.mount("/uploads", StaticFiles(directory=str(config.UPLOAD_DIR)), name="uploads")


# ---------------------------------------------------------------- meta
@app.get("/api/config")
def get_config():
    return {
        "center": list(config.DEFAULT_CENTER),
        "hazard_types": config.HAZARD_TYPES,
        "statuses": config.STATUSES,
        "profiles": list(geo.PROFILES.keys()),
        "yolo_enabled": bool(config.YOLO_WEIGHTS),
    }


@app.get("/api/health")
def health():
    return {"status": "ok"}


# ---------------------------------------------------------------- detection + reports
@app.post("/api/detect")
async def detect_only(image: UploadFile = File(...)):
    """Analyse a photo without saving a report (used for the live preview in the UI)."""
    raw = await _read_image(image)
    return detector.detect(raw)


async def _read_image(image: UploadFile) -> bytes:
    raw = await image.read()
    if len(raw) > MAX_UPLOAD:
        raise HTTPException(413, "Image too large (max 8 MB)")
    try:
        Image.open(io.BytesIO(raw)).verify()
    except Exception:
        raise HTTPException(400, "File is not a valid image")
    return raw


@app.post("/api/reports", status_code=201)
async def create_report(
    lat: float = Form(..., ge=-90, le=90),
    lng: float = Form(..., ge=-180, le=180),
    image: Optional[UploadFile] = File(None),
    hazard_type: Optional[str] = Form(None),
    severity: Optional[int] = Form(None, ge=1, le=3),
    description: Optional[str] = Form(None, max_length=500),
    db: Session = Depends(get_db),
):
    if hazard_type and hazard_type not in config.HAZARD_TYPES:
        raise HTTPException(422, f"hazard_type must be one of {config.HAZARD_TYPES}")
    if not image and not hazard_type:
        raise HTTPException(422, "Provide a photo and/or a hazard_type")

    source, confidence, image_name, detection = "manual", None, None, None
    final_type, final_sev = hazard_type, severity or 2

    if image is not None:
        raw = await _read_image(image)
        detection = detector.detect(raw)
        image_name = f"{uuid.uuid4().hex}.jpg"
        Image.open(io.BytesIO(raw)).convert("RGB").save(config.UPLOAD_DIR / image_name, "JPEG", quality=85)
        if detection["detections"]:
            best = detection["detections"][0]
            confidence, source = best["confidence"], detection["source"]
            if not final_type:
                final_type = best["label"]
                final_sev = severity or best["severity"]
        if not final_type:
            raise HTTPException(422, "No hazard detected automatically; please choose a hazard_type")

    report = Report(lat=lat, lng=lng, hazard_type=final_type, severity=final_sev, confidence=confidence,
                    source=source, description=description, image_path=image_name)
    db.add(report)
    db.commit()
    db.refresh(report)
    return {"report": report.to_dict(), "detection": detection}


@app.get("/api/reports")
def list_reports(
    hazard_type: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 500,
    db: Session = Depends(get_db),
):
    q = db.query(Report)
    if hazard_type:
        q = q.filter(Report.hazard_type == hazard_type)
    if status:
        q = q.filter(Report.status == status)
    rows = q.order_by(Report.created_at.desc()).limit(min(limit, 2000)).all()
    return [r.to_dict() for r in rows]


class StatusUpdate(BaseModel):
    status: str


@app.patch("/api/reports/{report_id}")
def update_status(report_id: int, body: StatusUpdate, db: Session = Depends(get_db)):
    if body.status not in config.STATUSES:
        raise HTTPException(422, f"status must be one of {config.STATUSES}")
    r = db.get(Report, report_id)
    if not r:
        raise HTTPException(404, "Report not found")
    r.status = body.status
    db.commit()
    return r.to_dict()


@app.get("/api/heatmap")
def heatmap(db: Session = Depends(get_db)):
    """[[lat, lng, intensity 0..1], ...] for unresolved hazards."""
    rows = db.query(Report).filter(Report.status != "resolved").all()
    return [[r.lat, r.lng, round(min(1.0, geo.BASE_WEIGHT.get(r.hazard_type, 2) * r.severity / 12), 2)] for r in rows]


# ---------------------------------------------------------------- routing
class Point(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lng: float = Field(..., ge=-180, le=180)


class RouteRequest(BaseModel):
    start: Point
    end: Point
    profile: str = "default"


@app.post("/api/route")
def route(req: RouteRequest, db: Session = Depends(get_db)):
    if req.profile not in geo.PROFILES:
        raise HTTPException(422, f"profile must be one of {list(geo.PROFILES)}")
    try:
        cands = routing.get_candidates((req.start.lat, req.start.lng), (req.end.lat, req.end.lng))
    except ValueError as e:
        raise HTTPException(422, str(e))

    all_coords = [c for r in cands["routes"] for c in r["coords"]]
    s, n, w, e = geo.bbox(all_coords, pad_m=config.HAZARD_RADIUS_M * 2)
    hazards = (db.query(Report).filter(Report.status != "resolved", Report.lat.between(s, n), Report.lng.between(w, e)).all())

    results = []
    for i, r in enumerate(cands["routes"]):
        risk, safety, near = geo.score_route(r["coords"], hazards, req.profile, config.HAZARD_RADIUS_M)
        minutes = r["duration_s"] / 60
        results.append({
            "id": i,
            "coords": r["coords"],
            "distance_m": round(r["distance_m"]),
            "duration_min": round(minutes, 1),
            "risk": risk,
            "safety_score": safety,
            "hazard_count": len(near),
            "hazards": near,
            # each risk point is treated as costing 1.5 minutes of walking
            "cost": minutes + 1.5 * risk,
        })
    results.sort(key=lambda x: x["cost"])
    for rank, r in enumerate(results):
        r["recommended"] = rank == 0
        r["label"] = "Recommended" if rank == 0 else f"Alternative {rank}"
    fastest = min(results, key=lambda x: x["duration_min"])
    best = results[0]
    return {
        "profile": req.profile,
        "approximate": cands["approximate"],
        "note": cands["note"],
        "routes": results,
        "summary": {
            "recommended_is_fastest": best["id"] == fastest["id"],
            "extra_minutes": round(best["duration_min"] - fastest["duration_min"], 1),
            "hazards_avoided": max(0, fastest["hazard_count"] - best["hazard_count"]),
        },
    }


# ---------------------------------------------------------------- civic dashboard
@app.get("/api/dashboard")
def dashboard(db: Session = Depends(get_db)):
    rows: List[Report] = db.query(Report).all()
    by_type = Counter(r.hazard_type for r in rows)
    by_status = Counter(r.status for r in rows)

    cells = defaultdict(list)
    for r in rows:
        if r.status != "resolved":
            cells[(round(r.lat, 3), round(r.lng, 3))].append(r)  # ~110 m grid
    hotspots = []
    for (clat, clng), items in cells.items():
        if len(items) < 2:
            continue
        score = sum(geo.BASE_WEIGHT.get(i.hazard_type, 2) * i.severity for i in items)
        top = Counter(i.hazard_type for i in items).most_common(1)[0][0]
        hotspots.append({"lat": clat, "lng": clng, "count": len(items), "top_type": top, "priority_score": round(score, 1)})
    hotspots.sort(key=lambda h: h["priority_score"], reverse=True)

    recent = sorted(rows, key=lambda r: r.created_at or 0, reverse=True)[:10]
    return {
        "total": len(rows),
        "open": by_status.get("open", 0),
        "by_type": dict(by_type),
        "by_status": dict(by_status),
        "hotspots": hotspots[:10],
        "recent": [r.to_dict() for r in recent],
    }


# ---------------------------------------------------------------- frontend (built SPA), if present
DIST = config.BASE_DIR.parent / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=str(DIST / "assets")), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        f = DIST / full_path
        return FileResponse(f if f.is_file() else DIST / "index.html")
