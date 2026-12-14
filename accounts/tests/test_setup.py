"""Smoke tests for the project setup."""

from django.contrib.auth import get_user_model


def test_custom_user_model_is_active():
    assert get_user_model()._meta.label == "accounts.User"


def test_admin_requires_login(client):
    response = client.get("/admin/")
    assert response.status_code == 302
    assert "/admin/login/" in response["Location"]
