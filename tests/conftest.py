"""Settings shared by every QA test folder (tests/backend and tests/data_engineering)."""
import pytest


def pytest_sessionfinish(session, exitstatus):
    """A folder with no tests yet is not a failure.

    pytest normally exits with code 5 ("no tests collected"), which would turn CI red
    while a folder (e.g. tests/data_engineering/etl) is still empty.
    """
    if exitstatus == pytest.ExitCode.NO_TESTS_COLLECTED:
        session.exitstatus = pytest.ExitCode.OK
