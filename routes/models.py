from django.db import models
from django.db.models import Q


class FuelStation(models.Model):
    opis_id = models.PositiveIntegerField(primary_key=True)
    name = models.CharField(max_length=160)
    address = models.CharField(max_length=240)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=2)
    price_per_gallon = models.DecimalField(max_digits=12, decimal_places=9)
    sample_count = models.PositiveIntegerField()
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["state", "city"], name="fuel_state_city"),
            models.Index(fields=["latitude", "longitude"], name="fuel_lat_lon"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(price_per_gallon__gt=0, sample_count__gt=0, opis_id__gt=0),
                name="fuel_positive_values",
            ),
            models.CheckConstraint(
                condition=(
                    Q(latitude__isnull=True, longitude__isnull=True)
                    | Q(
                        latitude__isnull=False,
                        longitude__isnull=False,
                        latitude__range=(-90, 90),
                        longitude__range=(-180, 180),
                    )
                ),
                name="fuel_coordinate_pair",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.city}, {self.state})"
