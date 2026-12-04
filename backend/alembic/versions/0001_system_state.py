"""system state

Revision ID: 0001
Revises:
"""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "system_state",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=True),
        sa.Column("global_ingest_status", sa.String(16), nullable=False, server_default="ok"),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint("id = 1", name="system_state_single_row"),
    )
    op.execute("INSERT INTO system_state (id) VALUES (1)")


def downgrade() -> None:
    op.drop_table("system_state")
