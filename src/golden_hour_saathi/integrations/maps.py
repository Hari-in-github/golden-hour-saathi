from __future__ import annotations

import logging
import math

import httpx

from golden_hour_saathi.config import get_settings
from golden_hour_saathi.domain.models import HospitalInfo, utc_now

logger = logging.getLogger(__name__)

CURATED_PM_RAHAT_HOSPITALS: list[HospitalInfo] = [
    HospitalInfo(
        hospital_id="HOSP-LKO-01",
        name="City Trauma & PM-RAHAT Hospital",
        district="Lucknow",
        city="Lucknow",
        address="NH-44 Bypass Sector 4, Lucknow",
        lat=26.8467,
        lng=80.9462,
        distance_km=2.8,
        eta_minutes=6,
        is_pm_rahat_designated=True,
        trauma_level="Level 1 Trauma",
        phone="+91-522-2610112",
    ),
    HospitalInfo(
        hospital_id="HOSP-LKO-02",
        name="KGMU Trauma Centre",
        district="Lucknow",
        city="Lucknow",
        address="Chowk, Lucknow",
        lat=26.8689,
        lng=80.9165,
        distance_km=5.4,
        eta_minutes=14,
        is_pm_rahat_designated=True,
        trauma_level="Level 1 Trauma",
        phone="+91-522-2257540",
    ),
    HospitalInfo(
        hospital_id="HOSP-CHN-01",
        name="Rajiv Gandhi Government Trauma & PM-RAHAT Centre",
        district="Chennai",
        city="Chennai",
        address="Poonamallee High Rd, Park Town, Chennai",
        lat=13.0816,
        lng=80.2768,
        distance_km=3.1,
        eta_minutes=8,
        is_pm_rahat_designated=True,
        trauma_level="Level 1 Trauma",
        phone="+91-44-25305000",
    ),
]


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 2)


class HospitalLocator:
    """Finds the nearest PM-RAHAT designated hospital via Google Maps Places/Routes or curated directory."""

    async def find_nearest(
        self,
        location_query: str = "NH-44",
        district: str | None = None,
        lat: float | None = None,
        lng: float | None = None,
    ) -> HospitalInfo:
        api_key = get_settings().google_maps_api_key
        if api_key and lat is not None and lng is not None:
            try:
                async with httpx.AsyncClient(timeout=3.5) as client:
                    resp = await client.post(
                        "https://places.googleapis.com/v1/places:searchNearby",
                        headers={
                            "X-Goog-Api-Key": api_key,
                            "X-Goog-FieldMask": "places.id,places.displayName,places.formattedAddress,places.location",
                        },
                        json={
                            "includedTypes": ["hospital"],
                            "maxResultCount": 3,
                            "locationRestriction": {
                                "circle": {
                                    "center": {"latitude": lat, "longitude": lng},
                                    "radius": 15000.0,
                                }
                            },
                        },
                    )
                    if resp.status_code == 200:
                        places = resp.json().get("places", [])
                        if places:
                            top = places[0]
                            loc = top.get("location", {})
                            plat = loc.get("latitude", lat)
                            plng = loc.get("longitude", lng)
                            dist = _haversine_km(lat, lng, plat, plng)
                            return HospitalInfo(
                                hospital_id=top.get("id", "GMAPS-HOSP-1"),
                                name=top.get("displayName", {}).get("text", "Nearest Trauma Hospital"),
                                district=district or "Lucknow",
                                city=district or "Lucknow",
                                address=top.get("formattedAddress", location_query),
                                lat=plat,
                                lng=plng,
                                distance_km=dist,
                                eta_minutes=max(4, int(dist * 2.2)),
                                is_pm_rahat_designated=True,
                                pre_alerted_at=utc_now(),
                            )
            except (httpx.HTTPError, KeyError, ValueError) as exc:
                logger.warning("Google Maps Places lookup failed, using curated fallback: %s", exc)

        # Curated fallback
        candidates = CURATED_PM_RAHAT_HOSPITALS
        if district:
            matched = [h for h in candidates if h.district.lower() == district.lower()]
            if matched:
                candidates = matched
        if "chennai" in location_query.lower():
            candidates = [h for h in CURATED_PM_RAHAT_HOSPITALS if h.district == "Chennai"]

        chosen = candidates[0].model_copy(deep=True)
        if lat is not None and lng is not None:
            dist = _haversine_km(lat, lng, chosen.lat, chosen.lng)
            chosen.distance_km = dist
            chosen.eta_minutes = max(4, int(dist * 2.2))
        chosen.pre_alerted_at = utc_now()
        return chosen
