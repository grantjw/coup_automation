"""Vendor registry CRUD — shared between monitor and compare."""
from __future__ import annotations

import logging
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.vendor.models import Vendor

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/vendors")


class VendorCreate(BaseModel):
    name: str
    url: str
    login_id: str
    login_pw: str


class VendorUpdate(BaseModel):
    name: str | None = None
    url: str | None = None
    login_id: str | None = None
    login_pw: str | None = None


class VendorResponse(BaseModel):
    id: int
    name: str
    url: str
    login_id: str
    login_pw: str
    created_at: datetime

    model_config = {"from_attributes": True}


@router.get("", response_model=list[VendorResponse])
async def list_vendors(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Vendor).order_by(Vendor.name))
    return result.scalars().all()


@router.post("", response_model=VendorResponse)
async def create_vendor(body: VendorCreate, db: AsyncSession = Depends(get_db)):
    vendor = Vendor(name=body.name, url=body.url, login_id=body.login_id, login_pw=body.login_pw)
    db.add(vendor)
    await db.commit()
    await db.refresh(vendor)
    return vendor


@router.patch("/{vendor_id}", response_model=VendorResponse)
async def update_vendor(vendor_id: int, body: VendorUpdate, db: AsyncSession = Depends(get_db)):
    vendor = await db.get(Vendor, vendor_id)
    if not vendor:
        raise HTTPException(404, "Vendor not found")
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(vendor, field, value)
    await db.commit()
    await db.refresh(vendor)
    return vendor


@router.delete("/{vendor_id}")
async def delete_vendor(vendor_id: int, db: AsyncSession = Depends(get_db)):
    vendor = await db.get(Vendor, vendor_id)
    if not vendor:
        raise HTTPException(404, "Vendor not found")
    await db.delete(vendor)
    await db.commit()
    return {"ok": True}
