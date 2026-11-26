"""Add or roll back the isolated commercial expansion schema."""

import asyncio

from sqlalchemy import select

from .commerce_queue import ACTIVE
from .db import Base, CommerceJob, CommerceUsage, engine

TABLES = {
    "microsoft_accounts",
    "commerce_policies",
    "commerce_recipes",
    "commerce_jobs",
    "commerce_audit",
    "commerce_documents",
    "commerce_usage",
}
CHECKPOINTS = ("checkpoint_writes", "checkpoint_blobs", "checkpoints", "checkpoint_migrations")


def migrate():
    with engine.begin() as conn:
        Base.metadata.create_all(conn, tables=[t for t in Base.metadata.sorted_tables if t.name in TABLES])
    if engine.dialect.name == "postgresql":
        asyncio.run(setup_checkpoints())


async def setup_checkpoints():
    from .commerce_worker import checkpointer

    async with checkpointer() as saver:
        await saver.setup()


def rollback():
    from sqlalchemy import inspect

    with engine.begin() as conn:
        present = set(inspect(conn).get_table_names())
        if (
            "commerce_jobs" in present
            and conn.scalar(select(CommerceJob.id).where(CommerceJob.status.in_(ACTIVE)).limit(1))
        ) or (
            "commerce_usage" in present
            and conn.scalar(select(CommerceUsage.job_id).where(CommerceUsage.status == "reserved").limit(1))
        ):
            raise SystemExit("Quedan ejecuciones o reservas. Concílialas antes de retirar las tablas.")
        Base.metadata.drop_all(conn, tables=[t for t in Base.metadata.sorted_tables if t.name in TABLES])
        if engine.dialect.name == "postgresql":
            for table in CHECKPOINTS:
                conn.exec_driver_sql(f"DROP TABLE IF EXISTS {table}")
