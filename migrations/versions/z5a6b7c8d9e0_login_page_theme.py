"""add login page theme setting

Revision ID: z5a6b7c8d9e0
Revises: y3z4a5b6c7d8
Create Date: 2026-12-29

"""
from alembic import op
import sqlalchemy as sa

revision = 'z5a6b7c8d9e0'
down_revision = 'y3z4a5b6c7d8'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    exists = bind.execute(
        sa.text("SELECT 1 FROM app_setting WHERE key = 'login_page_theme'")
    ).fetchone()
    if not exists:
        op.execute(
            "INSERT INTO app_setting (key, value) VALUES ('login_page_theme', 'original')"
        )


def downgrade():
    op.execute("DELETE FROM app_setting WHERE key = 'login_page_theme'")
