"""Run the cms contract tests with pytest. SQLite by default; CMS_TEST_POSTGRES=1 plus
POSTGRES_USER and POSTGRES_PASSWORD (optional POSTGRES_HOST/POSTGRES_PORT) runs them on a
disposable PostgreSQL test database instead."""
import os
import sys

import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tests.settings")
sys.exit(pytest.main(["-q", "-p", "no:cacheprovider", *(sys.argv[1:] or ["tests"])]))
