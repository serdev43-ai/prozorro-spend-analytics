import pytest
from typer.testing import CliRunner

from psa.cli import app

pytestmark = pytest.mark.unit


def test_help_lists_all_commands() -> None:
    result = CliRunner().invoke(app, ["--help"])
    assert result.exit_code == 0
    for cmd in ("ingest", "load", "backfill", "bq-rehydrate", "export-marts"):
        assert cmd in result.output
