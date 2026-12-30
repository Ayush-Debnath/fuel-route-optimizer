"""HTTP endpoints for the fuel route optimizer."""

from rest_framework.decorators import api_view
from rest_framework.response import Response


@api_view(["GET"])
def health_check(request):
    """Report application availability without external API calls."""
    return Response(
        {
            "status": "ok",
            "service": "fuel-route-optimizer",
        }
    )
