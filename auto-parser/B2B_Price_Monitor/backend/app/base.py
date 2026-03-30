"""Shared SQLAlchemy base — imported by both monitor and compare models."""
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
