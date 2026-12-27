"""Shared fixtures for the test suite."""

import pytest


@pytest.fixture
def symlinks_available(tmp_path_factory):
    """Skip when the operating system does not let this user create symlinks."""
    folder = tmp_path_factory.mktemp("symlink-check")
    target = folder / "target"
    target.touch()
    try:
        (folder / "link").symlink_to(target)
    except OSError:
        pytest.skip("symlinks are not permitted for this user")
