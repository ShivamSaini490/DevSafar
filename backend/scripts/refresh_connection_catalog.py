"""Refresh the offline public-data hub catalog. Run explicitly, never at app startup."""

import csv
import io
import json
import re
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1] / "app" / "data"
AIRPORTS_URL = "https://raw.githubusercontent.com/davidmegginson/ourairports-data/main/airports.csv"
STATIONS_URL = "https://raw.githubusercontent.com/datameet/railways/master/stations.json"


def download(url: str) -> str:
    with urlopen(url, timeout=30) as response:
        return response.read().decode("utf-8-sig")


def airport_rows() -> list[tuple[str, str, str, str, str]]:
    return sorted(
        (
            row["iata_code"], row["municipality"], row["name"],
            row["latitude_deg"], row["longitude_deg"],
        )
        for row in csv.DictReader(io.StringIO(download(AIRPORTS_URL)))
        if row["iso_country"] == "IN"
        and row["scheduled_service"] == "yes"
        and re.fullmatch("[A-Z]{3}", row["iata_code"])
        and row["municipality"]
        and row["type"] not in {"closed", "heliport"}
    )


def station_rows() -> list[tuple[str, str, str, str, str]]:
    rows: dict[str, tuple[str, str, str, str, str]] = {}
    for feature in json.loads(download(STATIONS_URL))["features"]:
        geometry = feature.get("geometry")
        if not geometry or geometry.get("type") != "Point":
            continue
        coordinates = geometry.get("coordinates") or []
        if len(coordinates) != 2:
            continue
        lon, lat = coordinates
        if not (isinstance(lat, int | float) and isinstance(lon, int | float)
                and 6 <= lat <= 38 and 67 <= lon <= 98):
            continue
        properties = feature["properties"]
        code, name = properties.get("code") or "", properties.get("name") or ""
        if re.fullmatch("[A-Z0-9]{1,8}", code) and name.strip():
            rows.setdefault(code, (code, name, name, f"{lat:.6f}", f"{lon:.6f}"))
    return sorted(rows.values())


def main() -> None:
    airports, stations = airport_rows(), station_rows()
    if len(airports) < 50 or len(stations) < 1_000:
        raise ValueError("Unexpected catalog size; review upstream data before replacing snapshots")
    for filename, rows in (
        ("connection_airports.csv", airports), ("connection_stations.csv", stations),
    ):
        with (ROOT / filename).open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(("code", "city", "name", "latitude", "longitude"))
            writer.writerows(rows)
        print(f"{filename}: {len(rows)} hubs")


if __name__ == "__main__":
    main()
