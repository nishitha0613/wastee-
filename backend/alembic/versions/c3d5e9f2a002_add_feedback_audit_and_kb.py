"""add_feedback_audit_and_kb

Revision ID: c3d5e9f2a002
Revises: b2c4d8e1f001
Create Date: 2026-12-10 16:05:00.000000

"""
import json
from pathlib import Path
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "c3d5e9f2a002"
down_revision: Union[str, Sequence[str], None] = "b2c4d8e1f001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())

    if "classification_feedback" not in existing:
        op.create_table(
            "classification_feedback",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True, index=True),
            sa.Column(
                "waste_report_id",
                sa.Integer(),
                sa.ForeignKey("waste_reports.id", ondelete="CASCADE"),
                nullable=False,
                index=True,
            ),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
                index=True,
            ),
            sa.Column("predicted_fine_class", sa.String(length=64), nullable=True),
            sa.Column("predicted_category", sa.String(length=50), nullable=True),
            sa.Column("corrected_fine_class", sa.String(length=64), nullable=False),
            sa.Column("corrected_category", sa.String(length=50), nullable=False),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column(
                "reviewed_by_admin",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column(
                "review_status",
                sa.String(length=20),
                nullable=False,
                server_default="pending",
                index=True,
            ),
            sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        )

    if "admin_audit_log" not in existing:
        op.create_table(
            "admin_audit_log",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True, index=True),
            sa.Column(
                "admin_id",
                sa.Integer(),
                sa.ForeignKey("users.id", ondelete="SET NULL"),
                nullable=True,
                index=True,
            ),
            sa.Column("action", sa.String(length=80), nullable=False, index=True),
            sa.Column("target_type", sa.String(length=50), nullable=False),
            sa.Column("target_id", sa.Integer(), nullable=True),
            sa.Column("details", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False, index=True),
        )

    if "item_knowledge_base" not in existing:
        kb_table = op.create_table(
            "item_knowledge_base",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True, index=True),
            sa.Column("slug", sa.String(length=120), nullable=False, unique=True, index=True),
            sa.Column("item_name", sa.String(length=160), nullable=False, index=True),
            sa.Column("aliases", sa.Text(), nullable=True),
            sa.Column("fine_class", sa.String(length=64), nullable=False, index=True),
            sa.Column("waste_type", sa.String(length=50), nullable=False, index=True),
            sa.Column("category", sa.String(length=80), nullable=False),
            sa.Column("india_bin", sa.String(length=100), nullable=False),
            sa.Column("recommended_bin", sa.String(length=100), nullable=False),
            sa.Column("subtype", sa.String(length=100), nullable=True),
            sa.Column("do_steps", sa.Text(), nullable=True),
            sa.Column("dont_steps", sa.Text(), nullable=True),
            sa.Column("recyclable", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("is_hazardous", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("india_notes", sa.Text(), nullable=True),
            sa.Column("environmental_impact", sa.Text(), nullable=True),
        )

        # Seed knowledge base items from JSON if present
        kb_path = Path(__file__).resolve().parents[2] / "app" / "data" / "item_knowledge_base.json"
        if kb_path.exists():
            payload = json.loads(kb_path.read_text(encoding="utf-8"))
            items = payload.get("items", []) if isinstance(payload, dict) else payload
            rows = [
                {
                    "slug": item["slug"],
                    "item_name": item["item_name"],
                    "aliases": json.dumps(item.get("aliases", [])),
                    "fine_class": item["fine_class"],
                    "waste_type": item["waste_type"],
                    "category": item["category"],
                    "india_bin": item["india_bin"],
                    "recommended_bin": item["recommended_bin"],
                    "subtype": item.get("subtype"),
                    "do_steps": json.dumps(item.get("do_steps", [])),
                    "dont_steps": json.dumps(item.get("dont_steps", [])),
                    "recyclable": bool(item.get("recyclable", True)),
                    "is_hazardous": bool(item.get("is_hazardous", False)),
                    "india_notes": item.get("india_notes"),
                    "environmental_impact": item.get("environmental_impact"),
                }
                for item in items
            ]
            if rows:
                op.bulk_insert(kb_table, rows)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())
    for tbl in ("item_knowledge_base", "admin_audit_log", "classification_feedback"):
        if tbl in existing:
            op.drop_table(tbl)
