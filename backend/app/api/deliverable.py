from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from app.core.db import AsyncSessionLocal
from app.models.db import DeliverableVersion, Vendor

router = APIRouter()


@router.get("/vendors/{vendor_id}/register")
async def get_register(vendor_id: str):
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(DeliverableVersion)
            .where(DeliverableVersion.vendor_id == vendor_id)
            .order_by(DeliverableVersion.version_number.desc())
            .limit(1)
        )
        version = result.scalar_one_or_none()
        if not version:
            raise HTTPException(404, "No deliverable yet for this vendor")
        return {
            "version": version.version_number,
            "content_hash": version.content_hash,
            "content": version.content_json,
            "change_summary": version.change_summary,
        }


@router.get("/vendors")
async def list_vendors():
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(Vendor))
        vendors = result.scalars().all()
        return [{"id": v.id, "name": v.name} for v in vendors]
