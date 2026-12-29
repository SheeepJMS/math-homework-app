"""add app_setting for student page theme

Revision ID: y3z4a5b6c7d8
Revises: x2y3z4a5b6c7
Create Date: 2026-12-28

"""
from alembic import op
import sqlalchemy as sa

revision = 'y3z4a5b6c7d8'
down_revision = 'x2y3z4a5b6c7'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'app_setting',
        sa.Column('key', sa.String(length=80), nullable=False),
        sa.Column('value', sa.String(length=255), nullable=False),
        sa.PrimaryKeyConstraint('key'),
    )
    op.execute("INSERT INTO app_setting (key, value) VALUES ('student_page_theme', 'original')")


def downgrade():
    op.drop_table('app_setting')
