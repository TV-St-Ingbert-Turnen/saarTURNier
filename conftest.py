"""Settings for all tests."""

import pytest


@pytest.fixture(autouse=True)
def fast_password_hashing(settings):
    """Real password hashing is deliberately slow; tests don't need that."""
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
