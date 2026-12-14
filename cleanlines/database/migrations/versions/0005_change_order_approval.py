"""change order approval: numbers, status, reason, schedule impact and signature"""
from alembic import op
import sqlalchemy as sa

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None

STATUS = sa.Enum('DRAFT', 'SENT', 'APPROVED', 'DECLINED', name='changeorderstatus', native_enum=False, length=20)
REASON = sa.Enum('CUSTOMER_REQUEST', 'HIDDEN_PROBLEM', 'DESIGN_CHANGE', 'CODE_REQUIREMENT', 'OTHER',
                 name='changereason', native_enum=False, length=20)


def upgrade() -> None:
    # A NOT NULL column cannot be added to a table with rows in it, so this takes three steps:
    # add the columns empty, fill them in from what we know, then make them required.
    with op.batch_alter_table('change_orders', schema=None) as batch_op:
        batch_op.add_column(sa.Column('number', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('details', sa.String(), nullable=True))
        batch_op.add_column(sa.Column('reason', REASON, nullable=True))
        batch_op.add_column(sa.Column('days_added', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('status', STATUS, nullable=True))
        batch_op.add_column(sa.Column('answer_by', sa.Date(), nullable=True))
        batch_op.add_column(sa.Column('sent_on', sa.Date(), nullable=True))
        batch_op.add_column(sa.Column('approved_by', sa.String(), nullable=True))
        batch_op.add_column(sa.Column('new_finish', sa.Date(), nullable=True))
        batch_op.add_column(sa.Column('signature_key', sa.String(), nullable=True))

    op.execute("UPDATE change_orders SET details = '', days_added = 0")
    op.execute("UPDATE change_orders SET status = CASE WHEN approved THEN 'APPROVED' ELSE 'DRAFT' END")
    # Number each job's change orders 1, 2, 3... from the oldest to the newest.
    op.execute("""
        UPDATE change_orders SET number = (
            SELECT ranked.number FROM (
                SELECT id, row_number() OVER (PARTITION BY job_id ORDER BY created_at, id) AS number
                FROM change_orders
            ) AS ranked WHERE ranked.id = change_orders.id
        )""")

    with op.batch_alter_table('change_orders', schema=None) as batch_op:
        batch_op.alter_column('number', existing_type=sa.Integer(), nullable=False)
        batch_op.alter_column('details', existing_type=sa.String(), nullable=False)
        batch_op.alter_column('days_added', existing_type=sa.Integer(), nullable=False)
        batch_op.alter_column('status', existing_type=STATUS, nullable=False)
        batch_op.create_unique_constraint('uq_change_orders_job_number', ['job_id', 'number'])
        batch_op.drop_column('approved')


def downgrade() -> None:
    with op.batch_alter_table('change_orders', schema=None) as batch_op:
        batch_op.add_column(sa.Column('approved', sa.Boolean(), nullable=True))
    op.execute("UPDATE change_orders SET approved = (status = 'APPROVED')")
    with op.batch_alter_table('change_orders', schema=None) as batch_op:
        batch_op.alter_column('approved', existing_type=sa.Boolean(), nullable=False)
        batch_op.drop_constraint('uq_change_orders_job_number', type_='unique')
        for name in ('signature_key', 'new_finish', 'approved_by', 'sent_on', 'answer_by', 'status',
                     'days_added', 'reason', 'details', 'number'):
            batch_op.drop_column(name)
