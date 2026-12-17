"""initial pharmacy schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-16
"""
from alembic import op
import sqlalchemy as sa

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    import sys
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))
    from models import Base
    Base.metadata.create_all(bind=op.get_bind())


def downgrade() -> None:
    import sys
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))
    from models import Base
    Base.metadata.drop_all(bind=op.get_bind())
