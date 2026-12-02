"""Report Registry storage usage to the administrator status page."""

import sqlalchemy as sa
from alembic import op

revision = "0021_registry_storage_usage"
down_revision = "0020_registry_namespace_format"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The registry-gc worker is the only process with storage access, so it records
    # the measured size here for the web server to display.
    op.add_column("registry_gc_worker", sa.Column("storage_bytes", sa.BigInteger()))
    op.add_column(
        "registry_gc_worker", sa.Column("storage_measured_at", sa.DateTime(timezone=True))
    )


def downgrade() -> None:
    op.drop_column("registry_gc_worker", "storage_measured_at")
    op.drop_column("registry_gc_worker", "storage_bytes")
