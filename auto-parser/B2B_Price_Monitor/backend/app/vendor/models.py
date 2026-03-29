"""Vendor registry — shared credentials for website scraping."""
from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, Integer, Text
from app.base import Base


class Vendor(Base):
    __tablename__ = "vendors"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(Text, nullable=False)
    url = Column(Text, nullable=False)
    login_id = Column(Text, nullable=False)
    login_pw = Column(Text, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
