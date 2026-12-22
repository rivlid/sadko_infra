from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from backend.app.api.auth import CurrentUser, UserSummary
from backend.app.core.config import get_settings
from backend.app.core.database import get_session
from backend.app.db.models import InfrastructureAsset
from backend.app.integrations.proxmox import ProxmoxError, configured, get_cluster_resources

router = APIRouter(prefix="/api/integrations", tags=["integrations"])
SessionDep = Annotated[AsyncSession, Depends(get_session)]


def require_admin(user: UserSummary) -> None:
    if "admin" not in user.roles:
        raise HTTPException(status_code=403, detail="administrator role required")


def status_from_proxmox(value: object) -> str:
    if value == "running":
        return "online"
    if value == "stopped":
        return "offline"
    return "unknown"


@router.get("/proxmox")
async def proxmox_status(user: CurrentUser) -> dict[str, object]:
    require_admin(user)
    settings = get_settings()
    safe_url = settings.pve_url.rstrip("/") if settings.pve_url else None
    return {
        "configured": configured(settings),
        "url": safe_url,
        "verify_tls": settings.pve_verify_tls,
        "mode": "read-only inventory sync",
    }


@router.post("/proxmox/sync")
async def sync_proxmox(user: CurrentUser, session: SessionDep) -> dict[str, int | str]:
    require_admin(user)
    settings = get_settings()
    if not configured(settings):
        raise HTTPException(status_code=409, detail="Proxmox connection settings are missing")
    try:
        nodes, guests = await run_in_threadpool(get_cluster_resources, settings, "node"), await run_in_threadpool(
            get_cluster_resources, settings, "vm"
        )
    except ProxmoxError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None

    seen_vmids: set[int] = set()
    duplicate_vmids: set[int] = set()
    for item in guests:
        vmid = item.get("vmid")
        if isinstance(vmid, int):
            if vmid in seen_vmids:
                duplicate_vmids.add(vmid)
            seen_vmids.add(vmid)
    warnings = set(duplicate_vmids)

    existing_rows = (await session.scalars(
        select(InfrastructureAsset).where(InfrastructureAsset.external_source == "proxmox")
    )).all()
    existing = {row.external_id: row for row in existing_rows}
    incoming_id_by_key = {
        f"guest/{str(item.get('type') or 'vm').strip()}/{str(item.get('node') or '').strip()}/{item.get('vmid')}": item.get("vmid")
        for item in guests if item.get("vmid") is not None
    }
    incoming_vmids = {value for value in incoming_id_by_key.values() if isinstance(value, int)}
    if incoming_vmids:
        stored_guests = (await session.scalars(
            select(InfrastructureAsset).where(InfrastructureAsset.proxmox_vmid.in_(incoming_vmids))
        )).all()
        conflicts = sorted({row.proxmox_vmid for row in stored_guests if row.external_id != next(
            (key for key, vmid in incoming_id_by_key.items() if vmid == row.proxmox_vmid), None
        )})
        warnings.update(value for value in conflicts if value is not None)
    node_assets: dict[str, InfrastructureAsset] = {}
    created = 0
    updated = 0

    def upsert(external_id: str, *, name: str, kind: str, status: str, parent_id=None) -> InfrastructureAsset:
        nonlocal created, updated
        row = existing.get(external_id)
        if row is None:
            row = InfrastructureAsset(
                external_source="proxmox",
                external_id=external_id,
                name=name,
                kind=kind,
                status=status,
                parent_id=parent_id,
            )
            session.add(row)
            existing[external_id] = row
            created += 1
        else:
            row.name = name
            row.kind = kind
            row.status = status
            row.parent_id = parent_id
            updated += 1
        return row

    for item in nodes:
        node_name = str(item.get("node") or item.get("name") or "").strip()
        if not node_name:
            continue
        external_id = f"node/{node_name}"
        node_assets[node_name] = upsert(
            external_id,
            name=node_name,
            kind="server",
            status=status_from_proxmox(item.get("status")),
        )
    await session.flush()
    for item in guests:
        node_name = str(item.get("node") or "").strip()
        vmid = item.get("vmid")
        resource_type = str(item.get("type") or "vm").strip()
        if not node_name or vmid is None:
            continue
        parent = node_assets.get(node_name)
        external_id = f"guest/{resource_type}/{node_name}/{vmid}"
        guest_name = str(item.get("name") or f"{resource_type}-{vmid}").strip()
        upsert(
            external_id,
            name=guest_name,
            kind="container" if resource_type == "lxc" else "vm",
            status=status_from_proxmox(item.get("status")),
            parent_id=parent.id if parent else None,
        )
        guest_row = existing[external_id]
        guest_row.proxmox_vmid = int(vmid)

    await session.commit()
    warning = ""
    if warnings:
        values = ", ".join(str(value) for value in sorted(warnings))
        warning = f"Обнаружены дублирующие ID виртуальных машин Proxmox: {values}. Данные синхронизированы; проверьте ID и узлы."
    return {"status": "completed", "nodes": len(node_assets), "guests": len(guests), "created": created, "updated": updated, "warning": warning}
