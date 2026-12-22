from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.base import Base


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class Site(TimestampMixin, Base):
    __tablename__ = "sites"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)

    segments: Mapped[list["NetworkSegment"]] = relationship(back_populates="site")
    assets: Mapped[list["InfrastructureAsset"]] = relationship(back_populates="site")
    locations: Mapped[list["Location"]] = relationship(back_populates="site")


class Location(TimestampMixin, Base):
    __tablename__ = "locations"
    __table_args__ = (
        CheckConstraint("kind IN ('room', 'rack', 'other')", name="kind_allowed"),
        Index("ix_locations_site_id", "site_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    site_id: Mapped[UUID] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), nullable=False)
    parent_id: Mapped[UUID | None] = mapped_column(ForeignKey("locations.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)

    site: Mapped[Site] = relationship(back_populates="locations")
    parent: Mapped["Location | None"] = relationship(remote_side="Location.id", back_populates="children")
    children: Mapped[list["Location"]] = relationship(back_populates="parent")
    assets: Mapped[list["InfrastructureAsset"]] = relationship(back_populates="location")


class NetworkSegment(TimestampMixin, Base):
    __tablename__ = "network_segments"
    __table_args__ = (
        CheckConstraint("vlan_id IS NULL OR (vlan_id >= 1 AND vlan_id <= 4094)", name="vlan_range"),
        CheckConstraint("verification_status IN ('unverified', 'verified', 'stale')", name="verification_status_allowed"),
        Index("ix_network_segments_cidr", "cidr"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    site_id: Mapped[UUID | None] = mapped_column(ForeignKey("sites.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    cidr: Mapped[str] = mapped_column(String(49), nullable=False)
    vlan_id: Mapped[int | None] = mapped_column(Integer)
    purpose: Mapped[str | None] = mapped_column(String(240))
    gateway: Mapped[str | None] = mapped_column(String(45))
    verification_status: Mapped[str] = mapped_column(String(24), default="unverified", nullable=False)
    source: Mapped[str | None] = mapped_column(String(120))
    notes: Mapped[str | None] = mapped_column(Text)

    site: Mapped[Site | None] = relationship(back_populates="segments")
    interfaces: Mapped[list["NetworkInterface"]] = relationship(back_populates="segment")


class RouteObservation(TimestampMixin, Base):
    __tablename__ = "route_observations"
    __table_args__ = (
        CheckConstraint("route_type IN ('connected', 'via', 'dynamic', 'tunnel', 'host')", name="route_type_allowed"),
        Index("ix_route_observations_destination", "destination"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    destination: Mapped[str] = mapped_column(String(49), nullable=False)
    next_hop: Mapped[str | None] = mapped_column(String(45))
    interface_name: Mapped[str | None] = mapped_column(String(80))
    protocol: Mapped[str | None] = mapped_column(String(40))
    route_type: Mapped[str] = mapped_column(String(16), nullable=False)
    source_router_id: Mapped[UUID | None] = mapped_column(ForeignKey("infrastructure_assets.id", ondelete="SET NULL"))
    source: Mapped[str | None] = mapped_column(String(120))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class InfrastructureAsset(TimestampMixin, Base):
    __tablename__ = "infrastructure_assets"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('server', 'vm', 'container', 'network_device', 'storage', 'gateway', 'service', 'other')",
            name="kind_allowed",
        ),
        CheckConstraint(
            "status IN ('unknown', 'online', 'offline', 'stale', 'maintenance', 'error')",
            name="status_allowed",
        ),
        CheckConstraint("criticality IN ('low', 'medium', 'high', 'critical')", name="criticality_allowed"),
        UniqueConstraint("external_source", "external_id", name="uq_infrastructure_assets_external_source"),
        Index("ix_assets_kind_status", "kind", "status"),
        Index("ix_assets_site_id", "site_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    site_id: Mapped[UUID | None] = mapped_column(ForeignKey("sites.id", ondelete="SET NULL"))
    location_id: Mapped[UUID | None] = mapped_column(ForeignKey("locations.id", ondelete="SET NULL"))
    parent_id: Mapped[UUID | None] = mapped_column(ForeignKey("infrastructure_assets.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    hostname: Mapped[str | None] = mapped_column(String(253))
    primary_ip: Mapped[str | None] = mapped_column(String(45))
    status: Mapped[str] = mapped_column(String(24), default="unknown", nullable=False)
    criticality: Mapped[str] = mapped_column(String(16), default="medium", nullable=False)
    is_production: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    external_source: Mapped[str | None] = mapped_column(String(64))
    external_id: Mapped[str | None] = mapped_column(String(180))
    proxmox_vmid: Mapped[int | None] = mapped_column(Integer)

    site: Mapped[Site | None] = relationship(back_populates="assets")
    location: Mapped[Location | None] = relationship(back_populates="assets")
    parent: Mapped["InfrastructureAsset | None"] = relationship(
        remote_side="InfrastructureAsset.id", back_populates="children"
    )
    children: Mapped[list["InfrastructureAsset"]] = relationship(back_populates="parent")
    interfaces: Mapped[list["NetworkInterface"]] = relationship(
        back_populates="asset", cascade="all, delete-orphan"
    )


class NetworkInterface(TimestampMixin, Base):
    __tablename__ = "network_interfaces"
    __table_args__ = (Index("ix_network_interfaces_address", "ip_address"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    asset_id: Mapped[UUID] = mapped_column(
        ForeignKey("infrastructure_assets.id", ondelete="CASCADE"), nullable=False
    )
    segment_id: Mapped[UUID] = mapped_column(
        ForeignKey("network_segments.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str | None] = mapped_column(String(80))
    ip_address: Mapped[str | None] = mapped_column(String(45))
    mac_address: Mapped[str | None] = mapped_column(String(17))

    asset: Mapped[InfrastructureAsset] = relationship(back_populates="interfaces")
    segment: Mapped[NetworkSegment] = relationship(back_populates="interfaces")


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    username: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(180), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    auth_source: Mapped[str] = mapped_column(String(24), default="local", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    role_links: Mapped[list["UserRole"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    grants: Mapped[list["ScopeGrant"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class Role(Base):
    __tablename__ = "roles"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)

    user_links: Mapped[list["UserRole"]] = relationship(back_populates="role")


class UserRole(Base):
    __tablename__ = "user_roles"
    __table_args__ = (UniqueConstraint("user_id", "role_id"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    role_id: Mapped[UUID] = mapped_column(ForeignKey("roles.id", ondelete="CASCADE"), nullable=False)

    user: Mapped[User] = relationship(back_populates="role_links")
    role: Mapped[Role] = relationship(back_populates="user_links")


class ScopeGrant(Base):
    __tablename__ = "scope_grants"
    __table_args__ = (
        CheckConstraint(
            "(site_id IS NOT NULL AND segment_id IS NULL) OR "
            "(site_id IS NULL AND segment_id IS NOT NULL)",
            name="one_scope_target",
        ),
        UniqueConstraint("user_id", "site_id", "segment_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    site_id: Mapped[UUID | None] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"))
    segment_id: Mapped[UUID | None] = mapped_column(ForeignKey("network_segments.id", ondelete="CASCADE"))

    user: Mapped[User] = relationship(back_populates="grants")
