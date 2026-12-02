"""Database setup and the Report model (SQLAlchemy 2.x)."""
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, Float, Index, Integer, String, create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker

from .config import DATABASE_URL

is_sqlite = DATABASE_URL.startswith("sqlite")
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if is_sqlite else {},
    pool_pre_ping=not is_sqlite,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()


class Report(Base):
    __tablename__ = "reports"

    id = Column(Integer, primary_key=True, index=True)
    lat = Column(Float, nullable=False)
    lng = Column(Float, nullable=False)
    hazard_type = Column(String(32), nullable=False, index=True)
    severity = Column(Integer, nullable=False, default=1)  # 1 low .. 3 high
    confidence = Column(Float, nullable=True)  # detector confidence 0..1, null for manual
    source = Column(String(16), nullable=False, default="manual")  # yolo | heuristic | manual | seed
    status = Column(String(16), nullable=False, default="open", index=True)
    description = Column(String(500), nullable=True)
    image_path = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    __table_args__ = (Index("ix_reports_lat_lng", "lat", "lng"),)

    def to_dict(self):
        return {
            "id": self.id,
            "lat": self.lat,
            "lng": self.lng,
            "hazard_type": self.hazard_type,
            "severity": self.severity,
            "confidence": self.confidence,
            "source": self.source,
            "status": self.status,
            "description": self.description,
            "image_url": f"/uploads/{self.image_path}" if self.image_path else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


def init_db():
    if not is_sqlite:
        # PostGIS is available in the bundled docker-compose; enabling it is best-effort.
        try:
            with engine.begin() as conn:
                conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis"))
        except Exception:
            pass
    Base.metadata.create_all(bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
