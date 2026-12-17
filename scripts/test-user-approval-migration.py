#!/usr/bin/env python3
"""Verify approval migration preserves existing accounts and defaults new accounts to pending."""
from pathlib import Path
import sqlite3
import tempfile

migration = Path(__file__).resolve().parents[1] / "prisma/migrations/20261217190000_add_user_admin_approval/migration.sql"

with tempfile.TemporaryDirectory(prefix="dtmod2-approval-") as temp_dir:
    db_path = Path(temp_dir) / "test.sqlite"
    connection = sqlite3.connect(db_path)
    connection.execute('CREATE TABLE "users" ("id" TEXT PRIMARY KEY NOT NULL)')
    connection.executemany('INSERT INTO "users" ("id") VALUES (?)', [("existing-user",), ("existing-admin",)])
    connection.executescript(migration.read_text(encoding="utf-8"))

    existing = dict(connection.execute('SELECT "id", "is_approved" FROM "users"'))
    assert existing == {"existing-user": 1, "existing-admin": 1}, existing

    connection.execute('INSERT INTO "users" ("id") VALUES (?)', ("new-user",))
    new_user_approved = connection.execute(
        'SELECT "is_approved" FROM "users" WHERE "id" = ?', ("new-user",)
    ).fetchone()[0]
    assert new_user_approved == 0, new_user_approved

    connection.close()

print("user-approval migration tests passed")
