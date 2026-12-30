"""Tests for the fuel route API."""

from django.urls import reverse
from rest_framework import status


def test_health_check_returns_success(client):
    response = client.get(reverse("routes:health"))

    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {
        "status": "ok",
        "service": "fuel-route-optimizer",
    }


def test_health_check_rejects_post(client):
    response = client.post(reverse("routes:health"))

    assert response.status_code == status.HTTP_405_METHOD_NOT_ALLOWED
