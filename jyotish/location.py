"""Birth place -> coordinates -> timezone -> UTC birth time."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

from geopy.geocoders import Nominatim
from timezonefinder import TimezoneFinder

# OpenStreetMap's free geocoder. Its usage policy allows about 1 request per
# second and needs an identifying user agent; fine for a prototype. Swap for a
# paid geocoder (or a local GeoNames database) before real traffic.
_USER_AGENT = "astrosalute-prototype"


@dataclass(frozen=True)
class Place:
    name: str
    latitude: float
    longitude: float


def search_places(query: str, limit: int = 5) -> list[Place]:
    """Look up a place name. Raises geopy.exc.GeopyError on network/service errors."""
    geocoder = Nominatim(user_agent=_USER_AGENT, timeout=10)
    results = geocoder.geocode(query, exactly_one=False, limit=limit, language="en") or []
    return [Place(r.address, r.latitude, r.longitude) for r in results]


@lru_cache(maxsize=1)
def _finder() -> TimezoneFinder:
    return TimezoneFinder()


def timezone_for(latitude: float, longitude: float) -> str:
    """IANA timezone name, e.g. 'Asia/Kolkata'. Falls back to UTC at sea."""
    return _finder().timezone_at(lat=latitude, lng=longitude) or "UTC"


def local_to_utc(local: datetime, tz_name: str) -> datetime:
    """Convert a naive local birth time to UTC.

    Uses the IANA timezone history, so old offsets (e.g. India's wartime
    +6:30 in 1942-45) are applied automatically.
    """
    return local.replace(tzinfo=ZoneInfo(tz_name)).astimezone(timezone.utc)
