from __future__ import annotations

from sqlalchemy import Connection, MetaData, create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.schema import CreateTable

from .config import settings


class Base(DeclarativeBase):
    pass


engine = create_engine(settings.database_url, hide_parameters=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def get_db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def migrate_sqlite(connection: Connection | None = None) -> None:
    """Add nullable columns in place. Rebuild only for a legacy UNIQUE
    constraint that cannot be removed with DROP INDEX.
    """
    if engine.dialect.name != "sqlite":
        return
    if connection is None:
        with engine.begin() as transaction:
            transaction.exec_driver_sql("BEGIN IMMEDIATE")
            migrate_sqlite(transaction)
        return

    run = connection.exec_driver_sql
    columns = {row[1] for row in run("PRAGMA table_info(vault_records)")}
    if not columns:
        return
    for column in ("totp_encrypted", "permissions_json", "hidden_fields_encrypted"):
        if column not in columns:
            run(f"ALTER TABLE vault_records ADD COLUMN {column} TEXT")
            columns.add(column)

    if "deleted_at" not in columns:
        run("ALTER TABLE vault_records ADD COLUMN deleted_at DATETIME")
        columns.add("deleted_at")

    table = Base.metadata.tables["vault_records"]
    for _, name, unique, origin, _ in run("PRAGMA index_list(vault_records)").all():
        if not unique or origin == "pk":
            continue
        indexed = [row[0] for row in run("SELECT name FROM pragma_index_info(?)", (name,))]
        if indexed != ["password_fingerprint"]:
            continue
        if origin == "c":
            run("DROP INDEX " + connection.dialect.identifier_preparer.quote(name))
            break
        if columns != set(table.columns.keys()):
            raise RuntimeError("Unrecognized vault schema. Restore with the version that created it.")
        # No IF NOT EXISTS or DELETE: never reuse someone else's table.
        replacement = table.to_metadata(MetaData(), name="vault_records_migrated")
        connection.execute(CreateTable(replacement))
        names = ", ".join(table.columns.keys())
        run(f"INSERT INTO vault_records_migrated ({names}) SELECT {names} FROM vault_records")
        run("DROP TABLE vault_records")
        run("ALTER TABLE vault_records_migrated RENAME TO vault_records")
        break
    for index in table.indexes:
        index.create(connection, checkfirst=True)
