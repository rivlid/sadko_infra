import ipaddress
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import exists, false, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from backend.app.api.auth import CurrentUser, UserSummary
from backend.app.core.database import get_session
from backend.app.db.models import (
    InfrastructureAsset,
    NetworkInterface,
    NetworkSegment,
    Role,
    ScopeGrant,
    Site,
    User,
    UserRole,
)
from backend.app.security import hash_password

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
    kind: Literal["server", "vm", "container", "network_device", "storage", "gateway", "service", "other"]
    hostname: str | None = Field(default=None, max_length=253)
    primary_ip: str | None = Field(default=None, max_length=45)
    site_id: UUID | None = None
    segment_id: UUID | None = None
    description: str | None = None
    is_production: bool = False
    criticality: Literal["low", "medium", "high", "critical"] = "medium"
    parent_id: UUID | None = None
    proxmox_vmid: int | None = Field(default=None, ge=1, le=999999999)

    @field_validator("primary_ip")
    @classmethod
    def validate_ip(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                ipaddress.ip_address(value)
            except ValueError as exc:
                raise ValueError("primary_ip must be an IPv4 or IPv6 address") from exc
        return value


class UserCreate(BaseModel):
    username: str = Field(min_length=1, max_length=120, pattern=r"^[a-zA-Z0-9._-]+$")
    display_name: str = Field(min_length=1, max_length=180)
    password: str = Field(min_length=14, max_length=1024)
    role_code: Literal["viewer", "line1", "line2", "admin"]
    scope_type: Literal["global", "site", "segment"] = "global"
    scope_id: UUID | None = None


class AssetScopeUpdate(BaseModel):
    segment_id: UUID
    is_production: bool | None = None
    criticality: Literal["low", "medium", "high", "critical"] | None = None


class SiteUpdate(SiteCreate):
    pass


class SegmentUpdate(SegmentCreate):
    pass


class AssetUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=180)
    hostname: str | None = Field(default=None, max_length=253)
    primary_ip: str | None = Field(default=None, max_length=45)
    description: str | None = None
    is_production: bool = False
    criticality: Literal["low", "medium", "high", "critical"] = "medium"
    parent_id: UUID | None = None
    proxmox_vmid: int | None = Field(default=None, ge=1, le=999999999)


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
    parent_ids = {asset.parent_id for asset in assets if asset.parent_id}
    parent_names = {}
    if parent_ids:
        parent_names = {str(row.id): row.name for row in (await session.scalars(
            select(InfrastructureAsset).where(InfrastructureAsset.id.in_(parent_ids))
        )).all()}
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
            "parent_id": str(asset.parent_id) if asset.parent_id else None,
            "parent_name": parent_names.get(str(asset.parent_id)) if asset.parent_id else None,
            "proxmox_vmid": asset.proxmox_vmid,
            "external_source": asset.external_source,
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


@router.put("/sites/{site_id}")
async def update_site(site_id: UUID, data: SiteUpdate, user: CurrentUser, session: SessionDep) -> dict[str, str]:
    require_admin(user)
    row = await session.get(Site, site_id)
    if row is None:
        raise HTTPException(status_code=404, detail="site not found")
    duplicate = await session.scalar(select(Site.id).where(Site.code == data.code, Site.id != site_id))
    if duplicate:
        raise HTTPException(status_code=409, detail="site code already exists")
    row.name, row.code, row.description = data.name.strip(), data.code, data.description
    await session.commit()
    return {"id": str(row.id), "name": row.name, "code": row.code}


@router.delete("/sites/{site_id}", status_code=204)
async def delete_site(site_id: UUID, user: CurrentUser, session: SessionDep) -> None:
    require_admin(user)
    row = await session.get(Site, site_id)
    if row is None:
        raise HTTPException(status_code=404, detail="site not found")
    await session.delete(row)
    await session.commit()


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


@router.put("/segments/{segment_id}")
async def update_segment(segment_id: UUID, data: SegmentUpdate, user: CurrentUser, session: SessionDep) -> dict[str, str]:
    require_admin(user)
    row = await session.get(NetworkSegment, segment_id)
    if row is None:
        raise HTTPException(status_code=404, detail="network segment not found")
    if data.site_id and await session.get(Site, data.site_id) is None:
        raise HTTPException(status_code=404, detail="site not found")
    row.name, row.cidr, row.vlan_id = data.name.strip(), data.cidr, data.vlan_id
    row.site_id, row.purpose, row.gateway = data.site_id, data.purpose, data.gateway
    await session.commit()
    return {"id": str(row.id), "name": row.name, "cidr": row.cidr}


@router.delete("/segments/{segment_id}", status_code=204)
async def delete_segment(segment_id: UUID, user: CurrentUser, session: SessionDep) -> None:
    require_admin(user)
    row = await session.get(NetworkSegment, segment_id)
    if row is None:
        raise HTTPException(status_code=404, detail="network segment not found")
    if await session.scalar(select(NetworkInterface.id).where(NetworkInterface.segment_id == segment_id)):
        raise HTTPException(status_code=409, detail="remove or move linked assets before deleting this segment")
    await session.delete(row)
    await session.commit()


@router.post("/assets", status_code=201)
async def create_asset(data: AssetCreate, user: CurrentUser, session: SessionDep) -> dict[str, str]:
    require_admin(user)
    if data.site_id and await session.get(Site, data.site_id) is None:
        raise HTTPException(status_code=404, detail="site not found")
    segment = await session.get(NetworkSegment, data.segment_id) if data.segment_id else None
    if data.segment_id and segment is None:
        raise HTTPException(status_code=404, detail="segment not found")
    parent = await validate_proxmox_parent(session, data.parent_id, data.proxmox_vmid, data.kind)
    duplicate_vmid = await has_duplicate_proxmox_vmid(session, data.proxmox_vmid)
    row = InfrastructureAsset(
        name=data.name.strip(),
        kind=data.kind,
        hostname=data.hostname,
        primary_ip=data.primary_ip,
        site_id=data.site_id or (segment.site_id if segment else None),
        description=data.description,
        is_production=data.is_production,
        criticality=data.criticality,
        parent_id=parent.id if parent else None,
        proxmox_vmid=data.proxmox_vmid,
        external_source="proxmox" if data.proxmox_vmid is not None else None,
        external_id=f"guest/{'lxc' if data.kind == 'container' else 'qemu'}/{parent.name}/{data.proxmox_vmid}" if parent and data.proxmox_vmid is not None and not duplicate_vmid else None,
    )
    session.add(row)
    await session.flush()
    if duplicate_vmid and parent and data.proxmox_vmid is not None:
        row.external_id = f"manual/{parent.name}/{data.proxmox_vmid}/{row.id}"
    if segment:
        session.add(NetworkInterface(asset_id=row.id, segment_id=segment.id, ip_address=data.primary_ip))
    await session.commit()
    return {
        "id": str(row.id),
        "name": row.name,
        "warning": f"Дублирующий ID виртуальной машины Proxmox: {data.proxmox_vmid}" if duplicate_vmid else "",
    }


@router.put("/assets/{asset_id}")
async def update_asset(asset_id: UUID, data: AssetUpdate, user: CurrentUser, session: SessionDep) -> dict[str, str]:
    require_admin(user)
    row = await session.get(InfrastructureAsset, asset_id)
    if row is None:
        raise HTTPException(status_code=404, detail="asset not found")
    parent = await validate_proxmox_parent(session, data.parent_id, data.proxmox_vmid, row.kind)
    duplicate_vmid = await has_duplicate_proxmox_vmid(session, data.proxmox_vmid, excluding=asset_id)
    row.name = data.name.strip()
    row.hostname, row.primary_ip = data.hostname, data.primary_ip
    row.description, row.is_production, row.criticality = data.description, data.is_production, data.criticality
    row.parent_id, row.proxmox_vmid = parent.id if parent else None, data.proxmox_vmid
    if data.proxmox_vmid is None and not (row.kind == "server" and row.external_source == "proxmox"):
        row.external_source, row.external_id = None, None
    elif data.proxmox_vmid is not None:
        row.external_source = "proxmox"
        row.external_id = (
            f"duplicate/{parent.name}/{data.proxmox_vmid}/{asset_id}" if duplicate_vmid
            else f"guest/{'lxc' if row.kind == 'container' else 'qemu'}/{parent.name}/{data.proxmox_vmid}"
        )
    await session.commit()
    return {
        "id": str(row.id),
        "name": row.name,
        "warning": f"Дублирующий ID виртуальной машины Proxmox: {data.proxmox_vmid}" if duplicate_vmid else "",
    }


async def validate_proxmox_parent(session: AsyncSession, parent_id: UUID | None, vmid: int | None, kind: str) -> InfrastructureAsset | None:
    is_guest = kind in {"vm", "container"}
    if not is_guest and vmid is None and parent_id is None:
        return None
    if not is_guest:
        raise HTTPException(status_code=422, detail="ID гипервизора можно указать только для ВМ или контейнера")
    if vmid is None or parent_id is None:
        raise HTTPException(status_code=422, detail="Укажите ID Proxmox и гипервизор для ВМ или контейнера")
    parent = await session.get(InfrastructureAsset, parent_id)
    if parent is None or parent.kind != "server" or parent.external_source != "proxmox":
        raise HTTPException(status_code=422, detail="Выберите узел Proxmox в качестве гипервизора")
    return parent


async def has_duplicate_proxmox_vmid(session: AsyncSession, vmid: int | None, excluding: UUID | None = None) -> bool:
    if vmid is None:
        return False
    query = select(InfrastructureAsset).where(InfrastructureAsset.proxmox_vmid == vmid)
    if excluding is not None:
        query = query.where(InfrastructureAsset.id != excluding)
    return await session.scalar(query) is not None


@router.delete("/assets/{asset_id}", status_code=204)
async def delete_asset(asset_id: UUID, user: CurrentUser, session: SessionDep) -> None:
    require_admin(user)
    row = await session.get(InfrastructureAsset, asset_id)
    if row is None:
        raise HTTPException(status_code=404, detail="asset not found")
    await session.delete(row)
    await session.commit()


@router.patch("/assets/{asset_id}/scope")
async def assign_asset_scope(
    asset_id: UUID, data: AssetScopeUpdate, user: CurrentUser, session: SessionDep
) -> dict[str, str]:
    require_admin(user)
    asset = await session.get(InfrastructureAsset, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="asset not found")
    segment = await session.get(NetworkSegment, data.segment_id)
    if segment is None:
        raise HTTPException(status_code=404, detail="network segment not found")

    asset.site_id = segment.site_id or asset.site_id
    if data.is_production is not None:
        asset.is_production = data.is_production
    if data.criticality is not None:
        asset.criticality = data.criticality
    interfaces = (await session.scalars(
        select(NetworkInterface).where(NetworkInterface.asset_id == asset.id)
    )).all()
    matching = next((interface for interface in interfaces if interface.segment_id == segment.id), None)
    if matching is None:
        session.add(NetworkInterface(asset_id=asset.id, segment_id=segment.id, ip_address=asset.primary_ip))
    await session.commit()
    return {"id": str(asset.id), "name": asset.name, "segment": segment.cidr}


@router.get("/users")
async def list_users(user: CurrentUser, session: SessionDep) -> list[dict[str, object]]:
    require_admin(user)
    rows = (await session.execute(
        select(User, Role)
        .join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id)
        .order_by(User.username)
    )).all()
    result: list[dict[str, object]] = []
    for account, role in rows:
        grants = (await session.scalars(select(ScopeGrant).where(ScopeGrant.user_id == account.id))).all()
        scope_names: list[str] = []
        for grant in grants:
            if grant.site_id:
                site = await session.get(Site, grant.site_id)
                scope_names.append(f"Площадка: {site.name}" if site else "Площадка удалена")
            elif grant.segment_id:
                segment = await session.get(NetworkSegment, grant.segment_id)
                scope_names.append(f"Сегмент: {segment.name}" if segment else "Сегмент удалён")
        result.append({
            "id": str(account.id),
            "username": account.username,
            "display_name": account.display_name,
            "role_code": role.code,
            "role_name": role.name,
            "is_active": account.is_active,
            "scope": ", ".join(scope_names) if scope_names else "Все объекты" if role.code == "admin" else "Область не назначена",
        })
    return result


@router.post("/users", status_code=201)
async def create_user(data: UserCreate, user: CurrentUser, session: SessionDep) -> dict[str, str]:
    require_admin(user)
    if await session.scalar(select(User.id).where(User.username == data.username)):
        raise HTTPException(status_code=409, detail="username already exists")
    role = await session.scalar(select(Role).where(Role.code == data.role_code))
    if role is None:
        raise HTTPException(status_code=400, detail="role is unavailable")

    scope_target: Site | NetworkSegment | None = None
    if data.role_code == "admin":
        if data.scope_type != "global" or data.scope_id is not None:
            raise HTTPException(status_code=422, detail="administrator accounts use global scope")
    elif data.scope_type == "global" or data.scope_id is None:
        raise HTTPException(status_code=422, detail="select a site or network segment for this role")
    elif data.scope_type == "site":
        scope_target = await session.get(Site, data.scope_id)
        if scope_target is None:
            raise HTTPException(status_code=404, detail="site not found")
    else:
        scope_target = await session.get(NetworkSegment, data.scope_id)
        if scope_target is None:
            raise HTTPException(status_code=404, detail="network segment not found")

    account = User(
        username=data.username,
        display_name=data.display_name.strip(),
        password_hash=await run_in_threadpool(hash_password, data.password),
    )
    session.add(account)
    await session.flush()
    session.add(UserRole(user_id=account.id, role_id=role.id))
    if data.scope_type == "site" and scope_target is not None:
        session.add(ScopeGrant(user_id=account.id, site_id=scope_target.id))
    elif data.scope_type == "segment" and scope_target is not None:
        session.add(ScopeGrant(user_id=account.id, segment_id=scope_target.id))
    await session.commit()
    return {"id": str(account.id), "username": account.username, "role_code": role.code}
