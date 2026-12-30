"""URL configuration for the route API."""

from django.urls import path

from .api import OptimizeRoute
from .maps import route_map
from .views import health_check

app_name = "routes"

urlpatterns = [
    path("health/", health_check, name="health"),
    path("routes/optimize/", OptimizeRoute.as_view(), name="optimize-route"),
    path("maps/<uuid:token>/", route_map, name="route-map"),
]
