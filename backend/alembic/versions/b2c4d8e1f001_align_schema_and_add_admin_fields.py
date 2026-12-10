"""align_schema_and_add_admin_fields

Revision ID: b2c4d8e1f001
Revises: ac7bf893a07b
Create Date: 2026-12-10 16:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "b2c4d8e1f001"
down_revision: Union[str, Sequence[str], None] = "ac7bf893a07b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    # 1. Users: add is_active
    user_cols = {c["name"] for c in inspector.get_columns("users")}
    if "is_active" not in user_cols:
        with op.batch_alter_table("users") as batch_op:
            batch_op.add_column(
                sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true())
            )

    # 2. WasteReports: fix nullable mismatch + add fine-grained classifier columns
    wr_cols = {c["name"] for c in inspector.get_columns("waste_reports")}
    with op.batch_alter_table("waste_reports") as batch_op:
        batch_op.alter_column(
            "image_path",
            existing_type=sa.String(length=255),
            type_=sa.String(length=500),
            nullable=True,
        )
        batch_op.alter_column("waste_type", existing_type=sa.String(length=50), nullable=True)
        batch_op.alter_column("confidence", existing_type=sa.Float(), nullable=True)
        batch_op.alter_column("disposal_guidance", existing_type=sa.Text(), nullable=True)

        if "fine_class" not in wr_cols:
            batch_op.add_column(sa.Column("fine_class", sa.String(length=64), nullable=True))
            batch_op.create_index("ix_waste_reports_fine_class", ["fine_class"], unique=False)
        if "india_bin" not in wr_cols:
            batch_op.add_column(sa.Column("india_bin", sa.String(length=100), nullable=True))
        if "is_low_confidence" not in wr_cols:
            batch_op.add_column(
                sa.Column("is_low_confidence", sa.Boolean(), nullable=False, server_default=sa.false())
            )
        if "model_version" not in wr_cols:
            batch_op.add_column(sa.Column("model_version", sa.String(length=64), nullable=True))

    # 3. CollectionRequests: add geolocation + admin workflow columns
    cr_cols = {c["name"] for c in inspector.get_columns("collection_requests")}
    with op.batch_alter_table("collection_requests") as batch_op:
        if "lat" not in cr_cols:
            batch_op.add_column(sa.Column("lat", sa.Float(), nullable=True))
        if "lng" not in cr_cols:
            batch_op.add_column(sa.Column("lng", sa.Float(), nullable=True))
        if "rejection_reason" not in cr_cols:
            batch_op.add_column(sa.Column("rejection_reason", sa.Text(), nullable=True))
        if "assigned_to" not in cr_cols:
            batch_op.add_column(sa.Column("assigned_to", sa.Integer(), nullable=True))
            batch_op.create_foreign_key(
                "fk_collection_requests_assigned_to_users",
                "users",
                ["assigned_to"],
                ["id"],
                ondelete="SET NULL",
            )
        if "admin_notes" not in cr_cols:
            batch_op.add_column(sa.Column("admin_notes", sa.Text(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    cr_cols = {c["name"] for c in inspector.get_columns("collection_requests")}
    cr_fks = {fk["name"] for fk in inspector.get_foreign_keys("collection_requests")}
    with op.batch_alter_table("collection_requests") as batch_op:
        if "fk_collection_requests_assigned_to_users" in cr_fks:
            batch_op.drop_constraint("fk_collection_requests_assigned_to_users", type_="foreignkey")
        for col in ("admin_notes", "assigned_to", "rejection_reason", "lng", "lat"):
            if col in cr_cols:
                batch_op.drop_column(col)

    wr_cols = {c["name"] for c in inspector.get_columns("waste_reports")}
    wr_idx = {ix["name"] for ix in inspector.get_indexes("waste_reports")}
    with op.batch_alter_table("waste_reports") as batch_op:
        if "ix_waste_reports_fine_class" in wr_idx:
            batch_op.drop_index("ix_waste_reports_fine_class")
        for col in ("model_version", "is_low_confidence", "india_bin", "fine_class"):
            if col in wr_cols:
                batch_op.drop_column(col)

    user_cols = {c["name"] for c in inspector.get_columns("users")}
    if "is_active" in user_cols:
        with op.batch_alter_table("users") as batch_op:
            batch_op.drop_column("is_active")
