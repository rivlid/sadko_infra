"""Add Proxmox guest IDs and container kind."""

from alembic import op
import sqlalchemy as sa


revision = "0002_proxmox_guest_identity"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def replace_kind_constraint(allowed: str) -> None:
    table = "infrastructure_assets"
    bind = op.get_bind()
    for constraint in sa.inspect(bind).get_check_constraints(table):
        sqltext = (constraint.get("sqltext") or "").lower().replace('"', "")
        if "kind in" in sqltext and constraint.get("name"):
            op.drop_constraint(constraint["name"], table, type_="check")
    op.create_check_constraint(
        op.f("ck_infrastructure_assets_kind_allowed"),
        table,
        f"kind IN ({allowed})",
    )


def upgrade() -> None:
    op.add_column("infrastructure_assets", sa.Column("proxmox_vmid", sa.Integer(), nullable=True))
    replace_kind_constraint(
        "'server', 'vm', 'container', 'network_device', 'storage', 'gateway', 'service', 'other'"
    )


def downgrade() -> None:
    replace_kind_constraint("'server', 'vm', 'network_device', 'storage', 'gateway', 'service', 'other'")
    op.drop_column("infrastructure_assets", "proxmox_vmid")
