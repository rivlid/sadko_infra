import ipaddress
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import exists, false, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.api.auth import CurrentUser, UserSummary
from backend.app.core.database import get_session
from backend.app.db.models import (
    InfrastructureAsset,
    NetworkInterface,
    NetworkSegment,
    Site,
)

router = APIRouter(prefix="/api/catalog", tags=["catalog"])
SessionDep = Annotated[AsyncSession, Depends(get_session)]


class SiteCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    code: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    description: str | None = None


class SegmentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    cidr: str = Field(min_length=3, max_length=49)
    vlan_id: int | None = Field(default=None, ge=1, le=4094)
    site_id: UUID | None = None
    purpose: str | None = None
    gateway: str | None = Field(default=None, max_length=45)

    @field_validator("cidr")
    @classmethod
    def normalize_cidr(cls, value: str) -> str:
        try:
            return str(ipaddress.ip_network(value, strict=False))
        except ValueError as exc:
            raise ValueError("CIDR is invalid") from exc

    @field_validator("gateway")
    @classmethod
    def validate_gateway(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                ipaddress.ip_address(value)
            except ValueError as exc:
                raise ValueError("gateway must be an IPv4 or IPv6 address") from exc
        return value


class AssetCreate(BaseModel):
    name: str = Field(min_length=1, max_length=180)
    kind: Literal["server", "vm", "network_device", "storage", "gateway", "service", "other"]
    hostname: str | None = Field(default=None, max_length=253)
    primary_ip: str | None = Field(default=None, max_length=45)
    site_id: UUID | None = None
    segment_id: UUID | None = None
    description: str | None = None
    is_production: bool = False
    criticality: Literal["low", "medium", "high", "critical"] = "medium"

    @field_validator("primary_ip")
    @classmethod
    def validate_ip(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                ipaddress.ip_address(value)
            except ValueError as exc:
                raise ValueError("primary_ip must be an IPv4 or IPv6 address") from exc
        return value


def require_admin(user: UserSummary) -> None:
    if "admin" not in user.roles:
        raise HTTPException(status_code=403, detail="administrator role required")


async def effective_segment_ids(session: AsyncSession, user: UserSummary) -> set[UUID]:
    allowed = set(user.segment_ids)
    if user.site_ids:
        site_segment_ids = await session.scalars(
            select(NetworkSegment.id).where(NetworkSegment.site_id.in_(user.site_ids))
        )
        allowed.update(site_segment_ids.all())
    return allowed


@router.get("/assets")
async def list_assets(user: CurrentUser, session: SessionDep) -> list[dict[str, object]]:
    query = select(InfrastructureAsset).order_by(InfrastructureAsset.name)
    if "admin" not in user.roles:
        allowed = await effective_segment_ids(session, user)
        has_interface = exists(select(NetworkInterface.id).where(NetworkInterface.asset_id == InfrastructureAsset.id))
        has_allowed_interface = exists(
            select(NetworkInterface.id).where(
                NetworkInterface.asset_id == InfrastructureAsset.id,
                NetworkInterface.segment_id.in_(allowed),
            )
        ) if allowed else false()
        has_disallowed_interface = exists(
            select(NetworkInterface.id).where(
                NetworkInterface.asset_id == InfrastructureAsset.id,
                NetworkInterface.segment_id.not_in(allowed),
            )
        ) if allowed else has_interface
        site_allowed = InfrastructureAsset.site_id.in_(user.site_ids) if user.site_ids else false()
        query = query.where(
            or_(
                (site_allowed & ~has_interface),
                (has_allowed_interface & ~has_disallowed_interface),
            )
        )

    assets = (await session.scalars(query)).all()
    return [
        {
            "id": str(asset.id),
            "name": asset.name,
            "kind": asset.kind,
            "hostname": asset.hostname,
            "primary_ip": asset.primary_ip,
            "status": asset.status,
            "criticality": asset.criticality,
            "is_production": asset.is_production,
            "site_id": str(asset.site_id) if asset.site_id else None,
            "description": asset.description,
        }
        for asset in assets
    ]


@router.get("/segments")
async def list_segments(user: CurrentUser, session: SessionDep) -> list[dict[str, object]]:
    query = select(NetworkSegment).order_by(NetworkSegment.name)
    if "admin" not in user.roles:
        allowed = await effective_segment_ids(session, user)
        query = query.where(NetworkSegment.id.in_(allowed)) if allowed else query.where(False)
    rows = (await session.scalars(query)).all()
    return [
        {
            "id": str(row.id),
            "name": row.name,
            "cidr": row.cidr,
            "vlan_id": row.vlan_id,
            "site_id": str(row.site_id) if row.site_id else None,
            "purpose": row.purpose,
            "verification_status": row.verification_status,
        }
        for row in rows
    ]


@router.get("/sites")
async def list_sites(user: CurrentUser, session: SessionDep) -> list[dict[str, object]]:
    query = select(Site).order_by(Site.name)
    if "admin" not in user.roles:
        visible_site_ids = set(user.site_ids)
        allowed_segments = await effective_segment_ids(session, user)
        if allowed_segments:
            segment_sites = await session.scalars(
                select(NetworkSegment.site_id).where(
                    NetworkSegment.id.in_(allowed_segments), NetworkSegment.site_id.is_not(None)
                )
            )
            visible_site_ids.update(segment_sites.all())
        query = query.where(Site.id.in_(visible_site_ids)) if visible_site_ids else query.where(False)
    rows = (await session.scalars(query)).all()
    return [{"id": str(row.id), "name": row.name, "code": row.code} for row in rows]


@router.post("/sites", status_code=201)
async def create_site(data: SiteCreate, user: CurrentUser, session: SessionDep) -> dict[str, str]:
    require_admin(user)
    if await session.scalar(select(Site.id).where(Site.code == data.code)):
        raise HTTPException(status_code=409, detail="site code already exists")
    row = Site(name=data.name.strip(), code=data.code, description=data.description)
    session.add(row)
    await session.commit()
    return {"id": str(row.id), "name": row.name, "code": row.code}


@router.post("/segments", status_code=201)
async def create_segment(data: SegmentCreate, user: CurrentUser, session: SessionDep) -> dict[str, object]:
    require_admin(user)
    if data.site_id and await session.get(Site, data.site_id) is None:
        raise HTTPException(status_code=404, detail="site not found")
    row = NetworkSegment(
        name=data.name.strip(),
        cidr=data.cidr,
        vlan_id=data.vlan_id,
        site_id=data.site_id,
        purpose=data.purpose,
        gateway=data.gateway,
        verification_status="unverified",
        source="manual",
    )
    session.add(row)
    await session.commit()
    return {"id": str(row.id), "name": row.name, "cidr": row.cidr, "verification_status": row.verification_status}


@router.post("/assets", status_code=201)
async def create_asset(data: AssetCreate, user: CurrentUser, session: SessionDep) -> dict[str, str]:
    require_admin(user)
    if data.site_id and await session.get(Site, data.site_id) is None:
        raise HTTPException(status_code=404, detail="site not found")
    segment = await session.get(NetworkSegment, data.segment_id) if data.segment_id else None
    if data.segment_id and segment is None:
        raise HTTPException(status_code=404, detail="segment not found")
    row = InfrastructureAsset(
        name=data.name.strip(),
        kind=data.kind,
        hostname=data.hostname,
        primary_ip=data.primary_ip,
        site_id=data.site_id or (segment.site_id if segment else None),
        description=data.description,
        is_production=data.is_production,
        criticality=data.criticality,
    )
    session.add(row)
    await session.flush()
    if segment:
        session.add(NetworkInterface(asset_id=row.id, segment_id=segment.id, ip_address=data.primary_ip))
    await session.commit()
    return {"id": str(row.id), "name": row.name}
