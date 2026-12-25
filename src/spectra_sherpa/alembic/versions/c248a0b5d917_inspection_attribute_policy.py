"""Record which attribute values each new inspection connection sends, and its code key.

Existing connections keep no policy. They send no attribute values until the
scientist connects again and agrees to the new terms.
"""

import sqlalchemy as sa
from alembic import op

revision = "c248a0b5d917"
down_revision = "b137f649a271"
branch_labels = None
depends_on = None


def upgrade():
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("inspection_grant")}
    if "attribute_policy" not in columns:
        op.add_column("inspection_grant", sa.Column("attribute_policy", sa.JSON(), nullable=True))


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT 1 FROM inspection_grant WHERE attribute_policy IS NOT NULL LIMIT 1")):
        raise RuntimeError("Inspection attribute choices require reconciliation before downgrade")
    op.drop_column("inspection_grant", "attribute_policy")
