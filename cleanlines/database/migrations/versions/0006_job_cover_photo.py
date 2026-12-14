"""choose a job's cover photo, or none"""
from alembic import op
import sqlalchemy as sa

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # server_default fills in the rows that already exist, so every job keeps showing its latest photo.
    with op.batch_alter_table('jobs', schema=None) as batch_op:
        batch_op.add_column(sa.Column('hide_cover', sa.Boolean(), nullable=False, server_default=sa.false()))
    with op.batch_alter_table('photos', schema=None) as batch_op:
        batch_op.add_column(sa.Column('is_cover', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table('photos', schema=None) as batch_op:
        batch_op.drop_column('is_cover')
    with op.batch_alter_table('jobs', schema=None) as batch_op:
        batch_op.drop_column('hide_cover')
