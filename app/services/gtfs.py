import csv
import logging
import os
import tempfile
import zipfile
from functools import lru_cache
from pathlib import Path

import httpx


# Folder with the SPTrans GTFS files (trips.txt, shapes.txt, stop_times.txt
# and stops.txt).
# The files are large and are not committed; see the README.
GTFS_DIR = os.getenv("GTFS_DIR", "data/gtfs")

# Optional direct link to the GTFS .zip, used when the files are missing.
# SPTrans only offers the .zip after a login on its website, so the group
# hosts a copy (e.g. a GitHub release) and points this variable to it.
GTFS_URL = os.getenv("GTFS_URL")

# trips.txt + shapes.txt draw the route; trips.txt + stop_times.txt +
# stops.txt give the stops in route order. SPTrans' Olho Vivo only returns
# part of the stops of a line, sorted by stop code instead of route order.
SHAPE_FILES = ("trips.txt", "shapes.txt")
STOP_FILES = ("trips.txt", "stop_times.txt", "stops.txt")
GTFS_FILES = ("trips.txt", "shapes.txt", "stop_times.txt", "stops.txt")

logger = logging.getLogger(__name__)


class GTFS:
    """Reads route shapes and stops from the SPTrans GTFS.

    trips.txt maps a route (e.g. "875A-10") and a direction to a trip and
    its shape_id. shapes.txt has the points of each shape, which follow the
    streets; stop_times.txt has the stops of each trip in route order, and
    stops.txt the name and position of each stop.
    """

    def __init__(self, folder: str | Path = GTFS_DIR, url: str | None = GTFS_URL):
        self.folder = Path(folder)
        self.url = url
        self.shape_ids: dict[tuple[str, int], str] | None = None
        self.trip_ids: dict[tuple[str, int], str] | None = None
        self.stops: dict[str, dict] | None = None
        # Each shape and each trip is read once and then kept in memory.
        self.read_shape = lru_cache(maxsize=256)(self.read_shape)
        self.read_trip_stops = lru_cache(maxsize=256)(self.read_trip_stops)

    def has_files(self, names) -> bool:
        return all((self.folder / name).exists() for name in names)

    def available(self) -> bool:
        """True when the route shapes can be read."""
        return self.has_files(SHAPE_FILES)

    def stops_available(self) -> bool:
        return self.has_files(STOP_FILES)

    def download_if_missing(self, http_client: httpx.Client | None = None) -> bool:
        """Downloads the GTFS .zip from GTFS_URL when a file is missing.

        Only the GTFS_FILES are extracted. Returns True when the route
        shapes are available afterwards. A failed download is only logged,
        so the server still starts and routes fall back to the stops.
        """
        if self.has_files(GTFS_FILES):
            return True
        if not self.url:
            return self.available()

        http = http_client or httpx.Client(follow_redirects=True, timeout=300)
        try:
            with tempfile.TemporaryFile() as archive:
                with http.stream("GET", self.url) as response:
                    response.raise_for_status()
                    for chunk in response.iter_bytes():
                        archive.write(chunk)

                self.extract(archive)
        except (httpx.HTTPError, zipfile.BadZipFile, KeyError) as error:
            logger.warning("Could not download the GTFS from %s: %s", self.url, error)
            return self.available()
        finally:
            if http_client is None:
                http.close()

        logger.info("GTFS downloaded to %s", self.folder)
        return self.available()

    def extract(self, archive) -> None:
        with zipfile.ZipFile(archive) as zip_file:
            # The files may be inside a folder in the .zip.
            members = {Path(name).name: name for name in zip_file.namelist()}
            missing = [name for name in SHAPE_FILES if name not in members]
            if missing:
                raise KeyError(f"{', '.join(missing)} not in the .zip")

            self.folder.mkdir(parents=True, exist_ok=True)
            # The stop files are optional: without them the stops come
            # from SPTrans, as before.
            for name in (name for name in GTFS_FILES if name in members):
                with zip_file.open(members[name]) as source, open(
                    self.folder / name, "wb"
                ) as target:
                    while chunk := source.read(1024 * 1024):
                        target.write(chunk)

    def load_trips(self) -> None:
        self.shape_ids = {}
        self.trip_ids = {}
        with open(self.folder / "trips.txt", newline="", encoding="utf-8-sig") as file:
            for trip in csv.DictReader(file):
                # GTFS direction_id is 0 or 1, the same as the API direction.
                key = (trip["route_id"].upper(), int(trip["direction_id"]) + 1)
                self.shape_ids.setdefault(key, trip["shape_id"])
                self.trip_ids.setdefault(key, trip["trip_id"])

    def load_shape_ids(self) -> dict[tuple[str, int], str]:
        if self.shape_ids is None:
            self.load_trips()
        return self.shape_ids

    def load_trip_ids(self) -> dict[tuple[str, int], str]:
        if self.trip_ids is None:
            self.load_trips()
        return self.trip_ids

    def load_stops(self) -> dict[str, dict]:
        """Every stop of stops.txt, by stop_id, in the SPTrans format."""
        if self.stops is None:
            self.stops = {}
            with open(self.folder / "stops.txt", newline="", encoding="utf-8-sig") as file:
                for stop in csv.DictReader(file):
                    # Same keys as the SPTrans stops (cp, np, ed, py, px), so
                    # the callers do not care where the stops came from.
                    # SPTrans uses the GTFS stop_id as its stop code (cp).
                    stop_id = stop["stop_id"]
                    self.stops[stop_id] = {
                        # SPTrans sends cp as a number.
                        "cp": int(stop_id) if stop_id.isdigit() else stop_id,
                        "np": stop.get("stop_name"),
                        "ed": stop.get("stop_desc") or None,
                        "py": float(stop["stop_lat"]),
                        "px": float(stop["stop_lon"]),
                    }
        return self.stops

    def read_trip_stops(self, trip_id: str) -> tuple[str, ...]:
        """stop_ids of a trip in route order (stop_sequence)."""
        stops = []
        with open(self.folder / "stop_times.txt", newline="", encoding="utf-8-sig") as file:
            for stop_time in csv.DictReader(file):
                if stop_time["trip_id"] == trip_id:
                    stops.append((int(stop_time["stop_sequence"]), stop_time["stop_id"]))
        stops.sort()
        return tuple(stop_id for _, stop_id in stops)

    def route_stops(self, bus_line_code: str, direction: int) -> list[dict] | None:
        """Stops of a line in route order, or None when the GTFS does not have them.

        Each stop is a dict like the SPTrans ones: cp, np, ed, py, px.
        """
        if not self.stops_available():
            return None

        trip_id = self.load_trip_ids().get((bus_line_code.upper(), direction))
        if trip_id is None:
            return None

        all_stops = self.load_stops()
        stops = [
            dict(all_stops[stop_id])
            for stop_id in self.read_trip_stops(trip_id)
            if stop_id in all_stops
        ]
        return stops or None

    def read_shape(self, shape_id: str) -> list[list[float]]:
        points = []
        with open(self.folder / "shapes.txt", newline="", encoding="utf-8-sig") as file:
            for point in csv.DictReader(file):
                if point["shape_id"] == shape_id:
                    points.append((
                        int(point["shape_pt_sequence"]),
                        float(point["shape_pt_lon"]),
                        float(point["shape_pt_lat"]),
                    ))
        points.sort()
        # GeoJSON order: [longitude, latitude].
        return [[lon, lat] for _, lon, lat in points]

    def route_coordinates(
        self, bus_line_code: str, direction: int
    ) -> list[list[float]] | None:
        """Street geometry of a line, or None when the GTFS does not have it."""
        if not self.available():
            return None

        shape_id = self.load_shape_ids().get((bus_line_code.upper(), direction))
        if shape_id is None:
            return None

        return self.read_shape(shape_id) or None


gtfs = GTFS()


def get_gtfs() -> GTFS:
    return gtfs
