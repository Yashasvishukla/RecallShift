import os
from pathlib import Path

import psycopg
from psycopg import sql


def provision_roles(db):
    for role, variable in (
        ("recallshift_app", "APP_DB_PASSWORD"),
        ("recallshift_worker", "WORKER_DB_PASSWORD"),
    ):
        identifier = sql.Identifier(role)
        if not db.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (role,)).fetchone():
            db.execute(sql.SQL("CREATE ROLE {} LOGIN").format(identifier))
        db.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(identifier, sql.Literal(os.environ[variable])))
    db.execute("GRANT recallshift_app TO recallshift_worker")


def migrate():
    directory = Path(__file__).resolve().parents[1] / "backend"
    with psycopg.connect(autocommit=True) as db:
        db.execute("SELECT pg_advisory_lock(hashtext('recallshift_schema_migrations'))")
        with db.transaction():
            provision_roles(db)
            db.execute("""CREATE TABLE IF NOT EXISTS recallshift_schema_migrations (
                name text PRIMARY KEY,
                applied_at timestamptz NOT NULL DEFAULT now()
            )""")

        applied = {name for name, in db.execute("SELECT name FROM recallshift_schema_migrations")}
        for path in sorted(directory.glob("[0-9][0-9][0-9]_*.sql")):
            if path.name in applied:
                continue
            first, body = path.read_text().strip().split("\n", maxsplit=1)
            body, last = body.rsplit("\n", maxsplit=1)
            if (first, last) != ("BEGIN;", "COMMIT;"):
                raise ValueError(f"{path.name} must have a BEGIN and COMMIT wrapper.")
            # Apply the SQL and record it in a single transaction.
            with db.transaction():
                db.execute(body)
                db.execute("INSERT INTO recallshift_schema_migrations(name) VALUES (%s)", (path.name,))
            print(f"Applied {path.name}")
        print("Schema is ready.")


if __name__ == "__main__":
    migrate()
