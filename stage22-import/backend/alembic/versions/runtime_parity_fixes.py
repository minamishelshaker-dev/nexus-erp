"""Runtime parity fixes found by running the API against PostgreSQL.

1. Legacy NOT NULL columns without defaults that the ORM does not map (they made
   every INSERT through the ORM fail).
2. Enum labels: the ORM sends member NAMES (upper case); three PostgreSQL enums
   still carried lower-case labels.
3. Five columns declared as native PostgreSQL enums in the ORM but created as
   VARCHAR by the legacy chain (the ORM binds them as ::enum casts).

All steps are idempotent and safe on an empty or already-patched database.
Existing rows in the VARCHAR columns are upper-cased while converting; a legacy
value outside the enum labels will abort the migration (review before running on data).

Revision ID: runtime_parity_fixes
Revises: enforce_required_columns
"""
from alembic import op

revision = "runtime_parity_fixes"
down_revision = "enforce_required_columns"
branch_labels = None
depends_on = None

# (table, column, SQL default expression or None => drop NOT NULL)
LEGACY_COLUMNS = [
    ("users", "is_active", "true"),
    ("users", "is_verified", "false"),
    ("roles", "permissions", "'[]'::jsonb"),
    ("leads", "priority", None),
    ("journal_entries", "is_posted", "false"),
    ("journal_entries", "journal_type", None),
    ("partners", "credit_limit", None),
    ("partners", "credit_used", None),
    ("partners", "payment_terms", None),
    ("partners", "metadata", None),
    ("products", "is_saleable", "true"),
    ("products", "is_purchasable", "true"),
    ("products", "is_storable", "true"),
    ("products", "is_active", "true"),
    ("products", "attributes", None),
    ("products", "uom_name", None),
    ("stock_moves", "warehouse_id", None),
    ("stock_moves", "uom", None),
    ("purchase_orders", "currency", None),
    ("purchase_order_lines", "tax_rate", None),
    ("purchase_order_lines", "uom", None),
    ("bills_of_materials", "is_active", "true"),
    ("bills_of_materials", "product_uom", None),
    ("bom_lines", "product_uom", None),
    ("work_centers", "capacity", None),
    ("work_centers", "cost_hour", None),
    ("manufacturing_orders", "progress", None),
    ("manufacturing_orders", "product_uom", None),
]

ENUMS_TO_UPPERCASE = ["accounttype", "accountcategory", "bankstatementstate"]

# (table, column, enum type name, labels as sent by the ORM)
NATIVE_ENUM_COLUMNS = [
    ("products", "product_type", "producttype", ["PRODUCT", "SERVICE", "CONSUMABLE", "DIGITAL", "BUNDLE", "TEMPLATE"]),
    ("stock_moves", "move_type", "stockmovetype", ["IN", "OUT", "INTERNAL", "ADJUSTMENT", "RETURN_IN", "RETURN_OUT", "PRODUCTION", "LOSS"]),
    ("stock_moves", "state", "stockmovestate", ["DRAFT", "CONFIRMED", "DONE", "CANCELLED"]),
    ("purchase_orders", "state", "purchaseorderstate", ["DRAFT", "CONFIRMED", "APPROVED", "DONE", "CANCELLED"]),
    ("manufacturing_orders", "state", "mostate", ["DRAFT", "CONFIRMED", "PLANNED", "IN_PROGRESS", "DONE", "CANCELLED"]),
]


def upgrade() -> None:
    for table, column, default in LEGACY_COLUMNS:
        action = (
            f'SET DEFAULT {default}' if default is not None else 'DROP NOT NULL'
        )
        op.execute(
            f"""DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM information_schema.columns
             WHERE table_schema='public' AND table_name='{table}' AND column_name='{column}'
               AND is_nullable='NO' AND column_default IS NULL) THEN
    ALTER TABLE public."{table}" ALTER COLUMN "{column}" {action};
  END IF;
END $$;"""
        )

    for typname in ENUMS_TO_UPPERCASE:
        op.execute(
            f"""DO $$ DECLARE r record; BEGIN
  FOR r IN SELECT e.enumlabel FROM pg_type t JOIN pg_enum e ON e.enumtypid = t.oid
           WHERE t.typnamespace = 'public'::regnamespace AND t.typname = '{typname}'
             AND e.enumlabel <> upper(e.enumlabel)
             AND NOT EXISTS (SELECT 1 FROM pg_enum e2 WHERE e2.enumtypid = t.oid AND e2.enumlabel = upper(e.enumlabel))
  LOOP
    EXECUTE format('ALTER TYPE public.%I RENAME VALUE %L TO %L', '{typname}', r.enumlabel, upper(r.enumlabel));
  END LOOP;
END $$;"""
        )

    for table, column, typname, labels in NATIVE_ENUM_COLUMNS:
        label_sql = ", ".join(f"'{label}'" for label in labels)
        op.execute(
            f"""DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typnamespace='public'::regnamespace AND typname='{typname}') THEN
    CREATE TYPE public.{typname} AS ENUM ({label_sql});
  END IF;
  IF EXISTS (SELECT 1 FROM information_schema.columns
             WHERE table_schema='public' AND table_name='{table}' AND column_name='{column}'
               AND data_type='character varying') THEN
    ALTER TABLE public."{table}" ALTER COLUMN "{column}" TYPE public.{typname}
      USING upper("{column}")::public.{typname};
  END IF;
END $$;"""
        )


def downgrade() -> None:
    # Intentionally a no-op: these changes loosen legacy constraints and align types
    # with the ORM; reverting them would reintroduce the runtime failures.
    pass
