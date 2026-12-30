"""URL configuration for the route API."""

from django.urls import path

from .views import health_check

app_name = "routes"

urlpatterns = [
    path("health/", health_check, name="health"),
]
