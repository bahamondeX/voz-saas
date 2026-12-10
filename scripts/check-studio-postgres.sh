#!/bin/sh
set -eu
: "${PY_VOZ:?Use the existing Voz Python interpreter}"
: "${TEST_VOZ_PLATFORM_DATABASE_URL:?Set the disposable loopback PostgreSQL DSN}"
: "${TEST_VOZ_DISPOSABLE_PGDATA:?Set the exact disposable PostgreSQL data directory}"
export VOZ_REQUIRE_TEST_POSTGRES=1 PYTHONDONTWRITEBYTECODE=1
cd "$(dirname "$0")/../backend"
if [ "$#" = 0 ]; then
    set -- tests/test_connector_inventory.py tests/test_studio_notion_fixture.py tests/test_studio_notion_mutations.py tests/test_servicedesk.py
fi
exec "$PY_VOZ" -m pytest -p no:cacheprovider -q "$@"
