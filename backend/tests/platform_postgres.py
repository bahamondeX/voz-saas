"""Fail closed before the platform suite can reset a database."""

import os
from pathlib import Path

from sqlalchemy import make_url, text


def disposable_url(value):
    url = make_url(value)
    if (url.drivername != "postgresql+psycopg" or url.host not in {"127.0.0.1", "::1"}
            or url.database != "voz_platform_test" or not url.port or url.query):
        raise ValueError("Use PostgreSQL with psycopg on an explicit loopback port and database voz_platform_test.")
    return url


def verify_cluster(engine, expected_data_directory):
    expected = Path(expected_data_directory).resolve(strict=True)
    temporary_root = Path("/private/tmp").resolve()
    if (not expected.is_relative_to(temporary_root) or expected == temporary_root
            or expected.stat().st_uid != os.getuid() or not (expected / "PG_VERSION").is_file()):
        raise ValueError("The disposable PostgreSQL data directory must belong to you and be under /private/tmp.")
    with engine.connect() as connection:
        database, data_directory = connection.execute(
            text("SELECT current_database(), current_setting('data_directory')")
        ).one()
        if (engine.dialect.name != "postgresql" or database != "voz_platform_test"
                or Path(data_directory).resolve() != expected):
            raise ValueError("PostgreSQL connected to a database or cluster other than the disposable target.")
