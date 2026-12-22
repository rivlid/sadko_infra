"""Create the initial infrastructure inventory and access schema."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def uuid_column() -> sa.Column:
    return sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True)


def timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "sites",
        uuid_column(),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("description", sa.Text()),
        sa.UniqueConstraint("code", name="uq_sites_code"),
        *timestamps(),
    )
    op.create_table(
        "locations",
        uuid_column(),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("sites.id", ondelete="CASCADE"), nullable=False),
        sa.Column("parent_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("locations.id", ondelete="SET NULL")),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("description", sa.Text()),
        sa.CheckConstraint("kind IN ('room', 'rack', 'other')", name="ck_locations_kind_allowed"),
        *timestamps(),
    )
    op.create_index("ix_locations_site_id", "locations", ["site_id"])
    op.create_table(
        "network_segments",
        uuid_column(),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("sites.id", ondelete="SET NULL")),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("cidr", sa.String(49), nullable=False),
        sa.Column("vlan_id", sa.Integer()),
        sa.Column("purpose", sa.String(240)),
        sa.Column("gateway", sa.String(45)),
        sa.Column("verification_status", sa.String(24), nullable=False, server_default="unverified"),
        sa.Column("source", sa.String(120)),
        sa.Column("notes", sa.Text()),
        sa.CheckConstraint("vlan_id IS NULL OR (vlan_id >= 1 AND vlan_id <= 4094)", name="ck_network_segments_vlan_range"),
        sa.CheckConstraint("verification_status IN ('unverified', 'verified', 'stale')", name="ck_network_segments_verification_status_allowed"),
        *timestamps(),
    )
    op.create_index("ix_network_segments_cidr", "network_segments", ["cidr"])
    op.create_table(
        "infrastructure_assets",
        uuid_column(),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("sites.id", ondelete="SET NULL")),
        sa.Column("location_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("locations.id", ondelete="SET NULL")),
        sa.Column("parent_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("infrastructure_assets.id", ondelete="SET NULL")),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("name", sa.String(180), nullable=False),
        sa.Column("hostname", sa.String(253)),
        sa.Column("primary_ip", sa.String(45)),
        sa.Column("status", sa.String(24), nullable=False, server_default="unknown"),
        sa.Column("criticality", sa.String(16), nullable=False, server_default="medium"),
        sa.Column("is_production", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("description", sa.Text()),
        sa.Column("external_source", sa.String(64)),
        sa.Column("external_id", sa.String(180)),
        sa.CheckConstraint("kind IN ('server', 'vm', 'network_device', 'storage', 'gateway', 'service', 'other')", name="ck_infrastructure_assets_kind_allowed"),
        sa.CheckConstraint("status IN ('unknown', 'online', 'offline', 'stale', 'maintenance', 'error')", name="ck_infrastructure_assets_status_allowed"),
        sa.CheckConstraint("criticality IN ('low', 'medium', 'high', 'critical')", name="ck_infrastructure_assets_criticality_allowed"),
        sa.UniqueConstraint("external_source", "external_id", name="uq_infrastructure_assets_external_source"),
        *timestamps(),
    )
    op.create_index("ix_assets_kind_status", "infrastructure_assets", ["kind", "status"])
    op.create_index("ix_assets_site_id", "infrastructure_assets", ["site_id"])
    op.create_table(
        "route_observations",
        uuid_column(),
        sa.Column("destination", sa.String(49), nullable=False),
        sa.Column("next_hop", sa.String(45)),
        sa.Column("interface_name", sa.String(80)),
        sa.Column("protocol", sa.String(40)),
        sa.Column("route_type", sa.String(16), nullable=False),
        sa.Column("source_router_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("infrastructure_assets.id", ondelete="SET NULL")),
        sa.Column("source", sa.String(120)),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("route_type IN ('connected', 'via', 'dynamic', 'tunnel', 'host')", name="ck_route_observations_route_type_allowed"),
        *timestamps(),
    )
    op.create_index("ix_route_observations_destination", "route_observations", ["destination"])

    op.create_table(
        "network_interfaces",
        uuid_column(),
        sa.Column("asset_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("infrastructure_assets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("segment_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("network_segments.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", sa.String(80)),
        sa.Column("ip_address", sa.String(45)),
        sa.Column("mac_address", sa.String(17)),
        *timestamps(),
    )
    op.create_index("ix_network_interfaces_address", "network_interfaces", ["ip_address"])

    op.create_table(
        "users",
        uuid_column(),
        sa.Column("username", sa.String(120), nullable=False),
        sa.Column("display_name", sa.String(180), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("auth_source", sa.String(24), nullable=False, server_default="local"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("username", name="uq_users_username"),
        *timestamps(),
    )
    op.create_table(
        "roles",
        uuid_column(),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("description", sa.Text()),
        sa.UniqueConstraint("code", name="uq_roles_code"),
    )
    op.create_table(
        "user_roles",
        uuid_column(),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("roles.id", ondelete="CASCADE"), nullable=False),
        sa.UniqueConstraint("user_id", "role_id", name="uq_user_roles_user_id"),
    )
    op.create_table(
        "scope_grants",
        uuid_column(),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("sites.id", ondelete="CASCADE")),
        sa.Column("segment_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("network_segments.id", ondelete="CASCADE")),
        sa.CheckConstraint("(site_id IS NOT NULL AND segment_id IS NULL) OR (site_id IS NULL AND segment_id IS NOT NULL)", name="ck_scope_grants_one_scope_target"),
        sa.UniqueConstraint("user_id", "site_id", "segment_id", name="uq_scope_grants_user_id"),
    )

    roles = sa.table(
        "roles",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("code", sa.String),
        sa.column("name", sa.String),
        sa.column("description", sa.Text),
    )
    op.bulk_insert(
        roles,
        [
            {"id": "00000000-0000-4000-8000-000000000001", "code": "viewer", "name": "Только просмотр", "description": "Чтение объектов в назначенной области."},
            {"id": "00000000-0000-4000-8000-000000000002", "code": "line1", "name": "Первая линия", "description": "Просмотр и разрешённые базовые операции."},
            {"id": "00000000-0000-4000-8000-000000000003", "code": "line2", "name": "Вторая линия", "description": "Инфраструктурные операции в назначенной области; без настройки приложения."},
            {"id": "00000000-0000-4000-8000-000000000004", "code": "admin", "name": "Администратор", "description": "Управление приложением и инфраструктурой."},
        ],
    )


def downgrade() -> None:
    op.drop_table("scope_grants")
    op.drop_table("user_roles")
    op.drop_table("roles")
    op.drop_table("users")
    op.drop_index("ix_network_interfaces_address", table_name="network_interfaces")
    op.drop_table("network_interfaces")
    op.drop_index("ix_route_observations_destination", table_name="route_observations")
    op.drop_table("route_observations")
    op.drop_index("ix_assets_site_id", table_name="infrastructure_assets")
    op.drop_index("ix_assets_kind_status", table_name="infrastructure_assets")
    op.drop_table("infrastructure_assets")
    op.drop_index("ix_network_segments_cidr", table_name="network_segments")
    op.drop_table("network_segments")
    op.drop_index("ix_locations_site_id", table_name="locations")
    op.drop_table("locations")
    op.drop_table("sites")
