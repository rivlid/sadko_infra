from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from backend.app.core.config import get_settings
from backend.app.core.database import get_session
from backend.app.db.models import Role, ScopeGrant, User, UserRole
from backend.app.security import create_session, read_session, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])
SESSION_COOKIE = "sadko_session"
SessionDep = Annotated[AsyncSession, Depends(get_session)]


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=1024)


class UserSummary(BaseModel):
    id: UUID
    username: str
    display_name: str
    roles: list[str]
    site_ids: list[UUID]
    segment_ids: list[UUID]


async def load_user_context(session: AsyncSession, user: User) -> UserSummary:
    role_codes = list(
        (await session.scalars(
            select(Role.code).join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == user.id)
        )).all()
    )
    grants = list((await session.scalars(select(ScopeGrant).where(ScopeGrant.user_id == user.id))).all())
    return UserSummary(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        roles=role_codes,
        site_ids=[grant.site_id for grant in grants if grant.site_id is not None],
        segment_ids=[grant.segment_id for grant in grants if grant.segment_id is not None],
    )


async def current_user(request: Request, session: SessionDep) -> UserSummary:
    settings = get_settings()
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(status_code=401, detail="login required")
    parsed = read_session(token, settings.session_secret.get_secret_value())
    if parsed is None:
        raise HTTPException(status_code=401, detail="session expired")
    user_id, _ = parsed
    user = await session.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="account unavailable")
    return await load_user_context(session, user)


CurrentUser = Annotated[UserSummary, Depends(current_user)]


@router.post("/login")
async def login(data: LoginRequest, response: Response, session: SessionDep) -> UserSummary:
    user = await session.scalar(select(User).where(User.username == data.username))
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="invalid username or password")
    if not await run_in_threadpool(verify_password, data.password, user.password_hash):
        raise HTTPException(status_code=401, detail="invalid username or password")

    settings = get_settings()
    response.set_cookie(
        SESSION_COOKIE,
        create_session(user.id, settings.session_secret.get_secret_value(), settings.session_ttl_seconds),
        max_age=settings.session_ttl_seconds,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    return await load_user_context(session, user)


@router.post("/logout")
async def logout(response: Response) -> dict[str, str]:
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"status": "logged out"}


@router.get("/me", response_model=UserSummary)
async def me(user: CurrentUser) -> UserSummary:
    return user
