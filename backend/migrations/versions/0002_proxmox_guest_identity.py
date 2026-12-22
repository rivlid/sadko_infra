"""Add Proxmox guest IDs and container kind."""

from alembic import op
import sqlalchemy as sa


revision = "0002_proxmox_guest_identity"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("infrastructure_assets", sa.Column("proxmox_vmid", sa.Integer(), nullable=True))
    op.drop_constraint(op.f("ck_infrastructure_assets_kind_allowed"), "infrastructure_assets", type_="check")
    op.create_check_constraint(
        op.f("ck_infrastructure_assets_kind_allowed"),
        "infrastructure_assets",
        "kind IN ('server', 'vm', 'container', 'network_device', 'storage', 'gateway', 'service', 'other')",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_infrastructure_assets_kind_allowed"), "infrastructure_assets", type_="check")
    op.create_check_constraint(
        op.f("ck_infrastructure_assets_kind_allowed"),
        "infrastructure_assets",
        "kind IN ('server', 'vm', 'network_device', 'storage', 'gateway', 'service', 'other')",
    )
    op.drop_column("infrastructure_assets", "proxmox_vmid")
