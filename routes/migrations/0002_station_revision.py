"""SQLite revision shared by the web server and separate bulk import processes."""

from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("routes", "0001_initial")]
    operations = [
        migrations.RunSQL(
            [
                "CREATE TABLE routes_station_revision (id INTEGER PRIMARY KEY, version TEXT NOT NULL)",
                "INSERT INTO routes_station_revision VALUES (1, hex(randomblob(16)))",
            ],
            "DROP TABLE routes_station_revision",
        ),
        *[
            migrations.RunSQL(
                f"""CREATE TRIGGER station_revision_{action} AFTER {action} ON routes_fuelstation
                BEGIN
                    UPDATE routes_station_revision SET version = hex(randomblob(16)) WHERE id=1;
                END""",
                f"DROP TRIGGER station_revision_{action}",
            )
            for action in ("INSERT", "UPDATE", "DELETE")
        ],
    ]
