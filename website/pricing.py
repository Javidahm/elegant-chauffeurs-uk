import hashlib
import json
import math
import re
import threading
import time
from decimal import Decimal
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.core.cache import cache

NOMINATIM_SEARCH_URL = "https://nominatim.openstreetmap.org/search"
OSRM_ROUTE_URL = "https://router.project-osrm.org/route/v1/driving"
USER_AGENT = "UKElegantChauffeurs/1.0 (inquiries@ukelegantchauffeur.co.uk)"
REQUEST_TIMEOUT_SECONDS = 8
CACHE_TTL_SECONDS = 7 * 24 * 60 * 60
AIRPORT_PATTERN = re.compile(r"airport|\((LHR|LGW|STN|LTN|LCY|SEN)\)", re.IGNORECASE)
HOURS_PATTERN = re.compile(r"(\d{1,2})(?:\s+hours?)?", re.IGNORECASE)
TIME_PATTERN = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")

RATE_CARDS = {
    "Mercedes-Benz E Class": {
        "minimum": Decimal("65"),
        "base": Decimal("25"),
        "tiers": (
            (20, Decimal("3.5")),
            (60, Decimal("2.9")),
            (120, Decimal("2.2")),
            (math.inf, Decimal("1.8")),
        ),
        "hourly": Decimal("60"),
        "day": Decimal("460"),
        "extra_mile": Decimal("2.5"),
    },
    "Mercedes-Benz S Class": {
        "minimum": Decimal("95"),
        "base": Decimal("50"),
        "tiers": (
            (20, Decimal("5")),
            (60, Decimal("4")),
            (120, Decimal("3")),
            (math.inf, Decimal("2.5")),
        ),
        "hourly": Decimal("75"),
        "day": Decimal("580"),
        "extra_mile": Decimal("3.5"),
    },
    "Mercedes-Benz V Class": {
        "minimum": Decimal("95"),
        "base": Decimal("50"),
        "tiers": (
            (20, Decimal("5")),
            (60, Decimal("4")),
            (120, Decimal("3.1")),
            (math.inf, Decimal("2.6")),
        ),
        "hourly": Decimal("70"),
        "day": Decimal("540"),
        "extra_mile": Decimal("3.5"),
    },
    "Mercedes-Benz Jet Class": {
        "minimum": Decimal("110"),
        "base": Decimal("0"),
        "tiers": ((math.inf, Decimal("11.5")),),
        "hourly": Decimal("110"),
        "day": Decimal("880"),
        "extra_mile": Decimal("11.5"),
    },
    "Mercedes-Benz Sprinter 15 Seater": {
        "minimum": Decimal("125"),
        "base": Decimal("0"),
        "tiers": ((math.inf, Decimal("15")),),
        "hourly": Decimal("125"),
        "day": Decimal("1000"),
        "extra_mile": Decimal("15"),
    },
    "Rolls-Royce Cullinan": {
        "minimum": Decimal("400"),
        "base": Decimal("0"),
        "tiers": ((math.inf, Decimal("40")),),
        "hourly": Decimal("400"),
        "day": Decimal("3200"),
        "extra_mile": Decimal("40"),
    },
    "Rolls-Royce Phantom": {
        "minimum": Decimal("400"),
        "base": Decimal("0"),
        "tiers": ((math.inf, Decimal("40")),),
        "hourly": Decimal("400"),
        "day": Decimal("3200"),
        "extra_mile": Decimal("40"),
    },
    "Rolls-Royce Ghost": {
        "minimum": Decimal("400"),
        "base": Decimal("0"),
        "tiers": ((math.inf, Decimal("40")),),
        "hourly": Decimal("400"),
        "day": Decimal("3200"),
        "extra_mile": Decimal("40"),
    },
    "Bentley": {
        "minimum": Decimal("375"),
        "base": Decimal("0"),
        "tiers": ((math.inf, Decimal("35.5")),),
        "hourly": Decimal("375"),
        "day": Decimal("3000"),
        "extra_mile": Decimal("35.5"),
    },
}


class RouteEstimateUnavailable(Exception):
    pass


_nominatim_lock = threading.Lock()
_last_nominatim_request = 0.0


def _cache_key(prefix, *values):
    normalized = "\x1f".join(value.strip().casefold() for value in values)
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return f"booking-price:{prefix}:{digest}"


def _fetch_json(url):
    request = Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            return json.loads(response.read())
    except (OSError, ValueError) as exc:
        raise RouteEstimateUnavailable from exc


def _geocode(address):
    cache_key = _cache_key("geocode", address)
    cached_coordinates = cache.get(cache_key)
    if cached_coordinates:
        return cached_coordinates

    global _last_nominatim_request
    with _nominatim_lock:
        delay = 1.0 - (time.monotonic() - _last_nominatim_request)
        if delay > 0:
            time.sleep(delay)
        _last_nominatim_request = time.monotonic()

    query = urlencode({
        "format": "jsonv2",
        "limit": 1,
        "countrycodes": "gb",
        "q": address,
    })
    result = _fetch_json(f"{NOMINATIM_SEARCH_URL}?{query}")
    try:
        location = result[0]
        latitude = float(location["lat"])
        longitude = float(location["lon"])
    except (IndexError, KeyError, TypeError, ValueError) as exc:
        raise RouteEstimateUnavailable from exc
    if not (49 <= latitude <= 61 and -9 <= longitude <= 2):
        raise RouteEstimateUnavailable

    coordinates = (latitude, longitude)
    cache.set(cache_key, coordinates, CACHE_TTL_SECONDS)
    return coordinates


def get_route_distance_miles(pickup, dropoff):
    cache_key = _cache_key("route", pickup, dropoff)
    cached_distance = cache.get(cache_key)
    if cached_distance is not None:
        return cached_distance

    pickup_latitude, pickup_longitude = _geocode(pickup)
    dropoff_latitude, dropoff_longitude = _geocode(dropoff)
    route_url = (
        f"{OSRM_ROUTE_URL}/"
        f"{pickup_longitude},{pickup_latitude};"
        f"{dropoff_longitude},{dropoff_latitude}"
        "?overview=false"
    )
    result = _fetch_json(route_url)
    try:
        route = result["routes"][0]
        if result.get("code") != "Ok":
            raise RouteEstimateUnavailable
        distance_meters = float(route["distance"])
    except (IndexError, KeyError, TypeError, ValueError) as exc:
        raise RouteEstimateUnavailable from exc
    if not math.isfinite(distance_meters) or distance_meters <= 0:
        raise RouteEstimateUnavailable

    miles = distance_meters / 1609.344
    cache.set(cache_key, miles, CACHE_TTL_SECONDS)
    return miles


def _parse_hours(value):
    match = HOURS_PATTERN.fullmatch((value or "").strip())
    if not match:
        return None
    hours = int(match.group(1))
    return hours if hours in {3, 4, 5, 6, 7, 8, 10, 12} else None


def _round_up_to_five(amount):
    return Decimal(math.ceil(amount / Decimal("5")) * 5)


def _transfer_fare(rate, miles):
    price = rate["base"]
    previous_limit = 0
    for limit, rate_per_mile in rate["tiers"]:
        segment_miles = max(0, min(miles, limit) - previous_limit)
        price += Decimal(str(segment_miles)) * rate_per_mile
        previous_limit = limit
        if miles <= limit:
            break
    return max(rate["minimum"], price)


def calculate_booking_estimate(
    *,
    trip,
    pickup,
    dropoff,
    service_time,
    hours,
    vehicle,
):
    if not vehicle or not vehicle.pricing_key:
        return None
    rate = RATE_CARDS.get(vehicle.pricing_key)
    if not rate:
        return None

    if (trip or "").casefold() == "by the hour":
        booked_hours = _parse_hours(hours)
        if booked_hours is None:
            return None
        if booked_hours >= 8:
            amount = rate["day"] + (booked_hours - 8) * rate["hourly"]
        else:
            amount = booked_hours * rate["hourly"]
        amount = _round_up_to_five(amount)
        included_miles = booked_hours * 10
        return (
            f"£{amount:.0f} ({booked_hours} hours, includes {included_miles} miles; "
            f"extra miles £{rate['extra_mile']:.2f} per mile.)"
        )

    if (trip or "").casefold() not in {"one way", "return"} or not pickup or not dropoff:
        return None
    if not TIME_PATTERN.fullmatch(service_time or ""):
        return None
    pickup_hour = int(service_time[:2])

    miles = get_route_distance_miles(pickup, dropoff)
    amount = _transfer_fare(rate, miles)
    airport_count = sum(bool(AIRPORT_PATTERN.search(location)) for location in (pickup, dropoff))
    amount += Decimal(airport_count * 10)
    if pickup_hour >= 23 or pickup_hour < 5:
        amount *= Decimal("1.1")
    if trip.casefold() == "return":
        amount *= Decimal("1.9")
    amount = _round_up_to_five(amount)
    notes = [f"about {math.ceil(miles)} road miles"]
    if airport_count:
        notes.append("airport fee included")
    if pickup_hour >= 23 or pickup_hour < 5:
        notes.append("night rate included")
    if trip.casefold() == "return":
        notes.append("return journey")
    return f"£{amount:.0f} ({'; '.join(notes)}; estimate subject to confirmation.)"
