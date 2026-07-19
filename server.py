import os
import json
import asyncio
import csv
import httpx
import time
from datetime import datetime, date as datetime_date, timedelta
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import List, Optional, Dict
from krakow_mpk import get_mpk_stops, get_mpk_departures
import re
from pathlib import Path

# ─────────────────────────────────────────────
# Cache przystanków
# ─────────────────────────────────────────────
wieliczka_stops_cache = None

# Cache linii i kierunków dla przystanków
# Klucz: "{system}:{stop_id}"  (np. "wieliczka:2359117:1898445")
# Wartość: {"lines": {"G3": set(["Golkowice Pętla", ...]), ...}, "updated": timestamp}
stop_lines_cache: Dict[str, dict] = {}

# Persistent cache file for stop lines (survives restarts)
STOP_LINES_CACHE_FILE = Path("stop_lines_cache.json")

GTFS_DIR = Path("ald-gtfs")
gtfs_cache: Dict[str, Optional[List[dict]]] = {
    "stops": None,
    "routes": None,
    "trips": None,
    "stop_times": None,
    "calendar": None,
    "calendar_dates": None,
}

def _load_gtfs_csv(file_name: str) -> List[dict]:
    file_path = GTFS_DIR / file_name
    if not file_path.exists():
        return []
    with file_path.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        return [row for row in reader]

def _load_gtfs_data():
    if gtfs_cache["stops"] is None:
        gtfs_cache["stops"] = _load_gtfs_csv("stops.txt")
        gtfs_cache["routes"] = _load_gtfs_csv("routes.txt")
        gtfs_cache["trips"] = _load_gtfs_csv("trips.txt")
        gtfs_cache["stop_times"] = _load_gtfs_csv("stop_times.txt")
        gtfs_cache["calendar"] = _load_gtfs_csv("calendar.txt")
        gtfs_cache["calendar_dates"] = _load_gtfs_csv("calendar_dates.txt")
    return gtfs_cache

def _parse_gtfs_date(value: str) -> Optional[datetime_date]:
    try:
        return datetime.strptime(value, "%Y%m%d").date()
    except Exception:
        return None

def _service_active_on_date(service_id: str, query_date: datetime_date) -> bool:
    data = _load_gtfs_data()
    calendar = data["calendar"] or []
    dates = data["calendar_dates"] or []

    exception_entries = [row for row in dates if row.get("service_id") == service_id]
    date_key = query_date.strftime("%Y%m%d")
    for entry in exception_entries:
        if entry.get("date") == date_key:
            if entry.get("exception_type") == "1":
                return True
            if entry.get("exception_type") == "2":
                return False

    service = next((row for row in calendar if row.get("service_id") == service_id), None)
    if not service:
        return False

    weekday_key = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"][query_date.weekday()]
    if service.get(weekday_key) != "1":
        return False

    start_date = _parse_gtfs_date(service.get("start_date", ""))
    end_date = _parse_gtfs_date(service.get("end_date", ""))
    if not start_date or not end_date:
        return False

    return start_date <= query_date <= end_date

def _parse_gtfs_time(value: str) -> int:
    parts = value.split(":")
    if len(parts) != 3:
        return 0
    hours, minutes, seconds = map(int, parts)
    return hours * 3600 + minutes * 60 + seconds


def _parse_stop_coordinates(stop_data):
    if not stop_data or len(stop_data) < 5:
        return None, None
    try:
        raw_lon = float(stop_data[3])
        raw_lat = float(stop_data[4])
    except Exception:
        return None, None

    # Wieliczka / MLD files store coords as lon/lat scaled by 1e6.
    if abs(raw_lon) > 90 or abs(raw_lat) > 90:
        raw_lon /= 1_000_000
        raw_lat /= 1_000_000
    return raw_lat, raw_lon


def _load_stop_lines_cache():
    global stop_lines_cache
    if not STOP_LINES_CACHE_FILE.exists():
        stop_lines_cache = {}
        return
    try:
        with STOP_LINES_CACHE_FILE.open("r", encoding="utf-8") as f:
            raw = json.load(f)
        for k, v in raw.items():
            lines = {}
            for line, dirs in v.get("lines", {}).items():
                lines[line] = set(dirs)
            stop_lines_cache[k] = {"lines": lines, "updated": v.get("updated", 0)}
    except Exception as e:
        print(f"Error loading stop lines cache: {e}")
        stop_lines_cache = {}

def _save_stop_lines_cache():
    try:
        serializable = {}
        for k, v in stop_lines_cache.items():
            serializable[k] = {
                "lines": {line: sorted(list(dirs)) for line, dirs in v.get("lines", {}).items()},
                "updated": v.get("updated", 0)
            }
        with STOP_LINES_CACHE_FILE.open("w", encoding="utf-8") as f:
            json.dump(serializable, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Error saving stop lines cache: {e}")

# Load persisted cache on startup
_load_stop_lines_cache()

def _update_stop_lines(system: str, stop_id: str, rows_with_directions):
    """Aktualizuje cache linii/kierunków dla danego przystanku."""
    key = f"{system}:{stop_id}"
    if key not in stop_lines_cache:
        stop_lines_cache[key] = {"lines": {}, "updated": 0}
    entry = stop_lines_cache[key]
    for line, direction in rows_with_directions:
        if not line:
            continue
        if line not in entry["lines"]:
            entry["lines"][line] = []
        if direction and direction not in entry["lines"][line]:
            entry["lines"][line].append(direction)
    entry["updated"] = int(time.time())
    # Persist changes so cache survives restarts
    try:
        _save_stop_lines_cache()
    except Exception:
        pass


def _parse_line_date_from_filename(name: str):
    match = re.match(r"^([A-Z0-9]+)_(\d{1,2})\.(\d{1,2})\.(\d{4})\.pdf$", name)
    if not match:
        return None
    line, day, month, year = match.groups()
    try:
        return datetime(int(year), int(month), int(day)).date()
    except Exception:
        return None


def _build_wieliczka_pdf_index():
    path = Path("wieliczka_timetables")
    if not path.exists() or not path.is_dir():
        return {}

    index = {}
    for file in path.glob("*.pdf"):
        name = file.name
        prefix = name.split("_")[0]
        file_date = _parse_line_date_from_filename(name)
        if prefix not in index or (file_date and index[prefix]["date"] and file_date > index[prefix]["date"]):
            index[prefix] = {"path": f"/timetables/{name}", "date": file_date, "name": name}
    return index


def _load_wieliczka_timetables():
    """Load parsed Wieliczka timetables from JSON files."""
    timetables = {}
    timetable_dir = Path("wieliczka_timetables")
    if not timetable_dir.exists() or not timetable_dir.is_dir():
        return {}
    for json_path in timetable_dir.glob("*.json"):
        try:
            with json_path.open("r", encoding="utf-8") as f:
                data = json.load(f)
            # Support both list format [{"linia": "J1", ...}] and object format {"linia": "Z1", ...}
            if isinstance(data, list) and data:
                entry = data[0]
            elif isinstance(data, dict):
                entry = data
            else:
                continue
            line = entry.get("linia")
            if line:
                timetables[line] = entry
        except Exception:
            continue
    return timetables


def _get_wieliczka_line_schedule(line_id: str):
    """Get line schedule for a specific Wieliczka line."""
    timetables = _load_wieliczka_timetables()
    line_data = timetables.get(line_id.upper())
    if not line_data:
        return None
    
    # Build response in format expected by frontend
    directions = []
    for kierunek in line_data.get("kierunki", []):
        direction_name = kierunek.get("nazwa", "")
        stops = []
        
        for trasa in kierunek.get("trasa", []):
            # Handle both formats: with "miejscowosc" (J1, B2, D2, R2) and without (G3, G4, etc.)
            stop_name = trasa.get("przystanek", "")
            if not stop_name:
                continue
            
            # Build schedule for all days
            schedule = {
                "weekday": trasa.get("odjazdy", {}).get("poniedzialek_piatek", []),
                "saturday": trasa.get("odjazdy", {}).get("soboty", []),
                "sunday": trasa.get("odjazdy", {}).get("niedziele", []),
            }
            
            stops.append({
                "name": stop_name,
                "schedule": schedule
            })
        
        directions.append({
            "name": direction_name,
            "stops": stops
        })
    
    return {
        "line": line_data.get("linia", ""),
        "name": f"Linia {line_data.get('linia', '')}",
        "carrier_color": "#05f234",
        "directions": directions
    }


async def _get_wieliczka_schedule_for_stop(stop_id: str, day: str):
    # Get stop name from API
    stop_name = None
    try:
        stop_name = (await api_get_departures(stop_id)).get("stop_name")
    except Exception:
        stop_name = f"Wieliczka {stop_id}"
    stop_name_lower = (stop_name or "").lower()
    
    # Load timetables from JSON
    timetables_data = _load_wieliczka_timetables()
    
    # Map day key to JSON field
    day_field_map = {
        "weekday": "poniedzialek_piatek",
        "saturday": "soboty",
        "sunday": "niedziele",
    }
    day_field = day_field_map.get(day, "poniedzialek_piatek")
    
    # Build schedule directly from JSON - only include lines that serve this stop
    schedule = []
    for line_code, line_data in timetables_data.items():
        for kierunek in line_data.get("kierunki", []):
            direction_name = kierunek.get("nazwa", "")
            # Check if this stop is in this direction's route
            for trasa in kierunek.get("trasa", []):
                json_stop_name = trasa.get("przystanek", "")
                # Normalize stop names for comparison - remove parenthetical suffixes
                json_stop_base = json_stop_name.split('(')[0].strip().lower()
                stop_base = stop_name_lower.split('(')[0].strip()
                if stop_base in json_stop_base or json_stop_base in stop_base:
                    # This stop is in this direction's route - get times
                    stop_times = trasa.get("odjazdy", {}).get(day_field, [])
                    schedule.append({
                        "line": line_code,
                        "direction": direction_name,
                        "times": stop_times,
                        "pdf_url": None,
                        "pdf_name": None,
                        "day": day,
                        "day_label": _get_day_label(day),
                    })
                    break  # Only add once per direction
    
    # Sort schedule by line and direction
    schedule.sort(key=lambda x: (x["line"], x["direction"]))
    
    return {
        "success": True,
        "stop_id": stop_id,
        "stop_name": stop_name or f"Wieliczka {stop_id}",
        "departures": schedule,
        "day": day,
        "day_label": _get_day_label(day),
    }


def _get_representative_date_for_schedule_day(day_key: str) -> datetime_date:
    today = datetime.now().date()
    weekday = today.weekday()
    if day_key == "saturday":
        offset = (5 - weekday) % 7
        return today + timedelta(days=offset)
    if day_key == "sunday":
        offset = (6 - weekday) % 7
        return today + timedelta(days=offset)
    if weekday < 5:
        return today
    return today + timedelta(days=(7 - weekday))


def _get_day_label(day_key: str) -> str:
    return {
        "weekday": "Pn-Pt",
        "saturday": "Sobota",
        "sunday": "Niedziela",
    }.get(day_key, "Pn-Pt")


def get_wieliczka_stops():
    global wieliczka_stops_cache
    if wieliczka_stops_cache is not None:
        return wieliczka_stops_cache

    file_path = "wieliczka_bus_stops.json"
    if not os.path.exists(file_path):
        return []

    try:
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        raw_stops = data.get("stops", [])
        stops_dict = {}
        for stop in raw_stops:
            if not isinstance(stop, list) or len(stop) < 5:
                continue
            stop_id = stop[0]
            simplified_id = stop[1]
            name = stop[2]
            lat, lon = _parse_stop_coordinates(stop)

            if name not in stops_dict:
                stops_dict[name] = []

            variant = {
                "stopId": str(stop_id),
                "label": f"{simplified_id}",
            }
            if lat is not None and lon is not None:
                variant["location"] = {"lat": lat, "lon": lon}
            stops_dict[name].append(variant)

        formatted_stops = []
        for name, variants in stops_dict.items():
            formatted_stops.append({"name": name, "variants": variants})

        wieliczka_stops_cache = formatted_stops
        return wieliczka_stops_cache
    except Exception as e:
        print(f"Error loading Wieliczka stops: {e}")
        return []


def get_mld_stops():
    """Pobiera przystanki Małopolskich dowozowych z lokalnego pliku"""
    file_path = "mld_bus_stops.json"
    if not os.path.exists(file_path):
        return []

    try:
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        raw_stops = data.get("stops", [])
        stops_dict = {}
        for stop in raw_stops:
            if not isinstance(stop, list) or len(stop) < 5:
                continue
            stop_id = stop[0]
            simplified_id = stop[1]
            name = stop[2]
            lat, lon = _parse_stop_coordinates(stop)

            if name not in stops_dict:
                stops_dict[name] = []

            variant = {
                "stopId": str(stop_id),
                "label": f"{simplified_id}",
            }
            if lat is not None and lon is not None:
                variant["location"] = {"lat": lat, "lon": lon}
            stops_dict[name].append(variant)

        formatted_stops = []
        for name, variants in stops_dict.items():
            formatted_stops.append({"name": name, "variants": variants})

        return formatted_stops
    except Exception as e:
        print(f"Error loading MLD stops: {e}")
        return []


# ─────────────────────────────────────────────
# Aplikacja FastAPI
# ─────────────────────────────────────────────
app = FastAPI(title="Kiedy Przyjedzie API")


@app.get("/")
def read_root():
    return FileResponse(os.path.join("static", "index.html"))


# ─────────────────────────────────────────────
# Unified stops – jeden endpoint dla frontu
# ─────────────────────────────────────────────
@app.get("/api/unified-stops")
async def api_unified_stops():
    """
    Zwraca przystanki obu systemów zgrupowane po nazwie.
    Przystanki o tej samej nazwie (niezależnie od systemu) trafiają do jednej grupy.
    """
    def normalize_stop_name(name: str) -> str:
        if not name:
            return ""
        s = name.lower()
        s = s.replace('.', '')
        # Usuń skróty dw./dw oraz słowo 'dworzec' żeby np. "Centrum Dw." zmapować do "Centrum"
        s = re.sub(r'\b(dw|dworzec)\b', '', s)
        s = re.sub(r'\s+', ' ', s).strip()
        return s
    wieliczka = get_wieliczka_stops()
    mpk = await get_mpk_stops()
    mld = get_mld_stops()
    # Budujemy słownik: nazwa_lower → {"name": ..., "variants": [...]}
    groups: Dict[str, dict] = {}

    for stop in wieliczka:
        key = normalize_stop_name(stop["name"])
        if key not in groups:
            groups[key] = {"name": stop["name"], "variants": []}
        for v in stop["variants"]:
            groups[key]["variants"].append({
                "id": v["stopId"],
                "system": "wieliczka",
                "carrier": "WST Wieliczka",
                "label": v["label"],
            })

    for stop in mpk:
        key = normalize_stop_name(stop["name"])
        if key not in groups:
            groups[key] = {"name": stop["name"], "variants": []}
        variant = {
            "id": str(stop["id"]),
            "system": "krakow",
            "carrier": "MPK Kraków",
            "label": "",
        }
        if stop.get("latitude") is not None and stop.get("longitude") is not None:
            variant["location"] = {"lat": stop["latitude"], "lon": stop["longitude"]}
        groups[key]["variants"].append(variant)

    for stop in mld:
        key = normalize_stop_name(stop["name"])
        if key not in groups:
            groups[key] = {"name": stop["name"], "variants": []}
        for v in stop["variants"]:
            variant = {
                "id": v["stopId"],
                "system": "mld",
                "carrier": "Małopolskie Dowozowe",
                "label": v["label"],
            }
            if v.get("location"):
                variant["location"] = v["location"]
            groups[key]["variants"].append(variant)

    sorted_stops = sorted(groups.values(), key=lambda s: s["name"])
    return {"stops": sorted_stops}


# ─────────────────────────────────────────────
# Cache linii / kierunków
# ─────────────────────────────────────────────
@app.get("/api/stop-lines/{system}/{stop_id:path}")
def api_stop_lines(system: str, stop_id: str):
    """
    Zwraca zapamiętane linie i kierunki dla danego przystanku.
    Cache jest uzupełniany automatycznie gdy ktoś odpyta odjazdy.
    """
    key = f"{system}:{stop_id}"
    entry = stop_lines_cache.get(key)
    if not entry:
        return {"lines": [], "cached": False, "updated": None}

    lines_list = [
        {"line": line, "directions": sorted(dirs)}
        for line, dirs in sorted(entry["lines"].items())
    ]
    return {"lines": lines_list, "cached": True, "updated": entry["updated"]}


# ─────────────────────────────────────────────
# Odjazdy Wieliczka
# ─────────────────────────────────────────────
@app.get("/api/stops")
def api_get_stops():
    stops = get_wieliczka_stops()
    return {"stops": stops}


@app.get("/api/departures/{stop_id:path}")
async def api_get_departures(stop_id: str):
    """Pobiera odjazdy z API wieliczka.kiedyprzyjedzie.pl"""
    url = f"https://wieliczka.kiedyprzyjedzie.pl/api/departures/{stop_id}"

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "application/json",
    }

    deps = []
    stop_name = "Przystanek Wieliczka"
    rows_for_cache = []

    try:
        async with httpx.AsyncClient(verify=False, timeout=10) as client:
            r = await client.get(url, headers=headers)
            if r.status_code == 200:
                data = r.json()
                stop_name = data.get("station_name", stop_name)
                directions_map = data.get("directions", {})
                rows = data.get("rows", [])

                for row in rows:
                    line = row.get("line_name", "")
                    if not line:
                        continue

                    direction_id = str(row.get("direction_id", ""))
                    direction = directions_map.get(direction_id, "")

                    if row.get("at_stop"):
                        time_raw = "Odjeżdża"
                    else:
                        time_raw = row.get("time", "")

                    deps.append({
                        "line": line,
                        "direction": direction,
                        "timeRaw": time_raw,
                        "type": "wieliczka",
                        "canceled": row.get("canceled", False),
                        "is_estimated": row.get("is_estimated", False),
                        "time_diff": row.get("time_diff", 0) or 0,
                        "static_time": row.get("static_time", "") or "",
                        "departure_seconds": row.get("departure"),
                        "vehicle_type": row.get("vehicle_type", 0),
                        "vehicle_attributes": row.get("vehicle_attributes", []),
                        "platform": row.get("platform", ""),
                    })
                    rows_for_cache.append((line, direction))

                # Aktualizuj cache linii
                _update_stop_lines("wieliczka", stop_id, rows_for_cache)
            else:
                print(f"Wieliczka departures API error: status {r.status_code} for stop {stop_id}")
    except Exception as e:
        print(f"Error fetching Wieliczka departures for stop {stop_id}: {e}")

    return {
        "success": True,
        "stop_id": stop_id,
        "stop_name": stop_name,
        "departures": deps,
    }


def _group_departures_by_line(departures):
    grouped = {}
    for row in departures:
        line = row.get("line", "?")
        direction = row.get("direction", "")
        departure = row.get("timeRaw") or row.get("departure_time") or row.get("departure")
        key = (line, direction)
        grouped.setdefault(key, []).append(departure)

    schedule = []
    for (line, direction), times in grouped.items():
        schedule.append({
            "line": line,
            "direction": direction,
            "times": sorted(times, key=lambda t: _parse_gtfs_time(t) if t and ":" in t else 0),
        })
    schedule.sort(key=lambda item: (item["line"], item["direction"]))
    return schedule


def _get_mld_schedule(stop_id: str, date_value: str):
    data = _load_gtfs_data()
    stops = data["stops"] or []
    routes = data["routes"] or []
    trips = data["trips"] or []
    stop_times = data["stop_times"] or []

    parts = stop_id.split(":")
    query_stop_id = parts[-1]
    stop_info = next((s for s in stops if s.get("stop_id") == query_stop_id), None)
    stop_name = stop_info.get("stop_name") if stop_info else stop_id

    trip_by_id = {trip["trip_id"]: trip for trip in trips}
    route_by_id = {route["route_id"]: route for route in routes}

    try:
        query_date = datetime.strptime(date_value, "%Y-%m-%d").date()
    except Exception:
        query_date = datetime.now().date()

    valid_trip_ids = {
        trip["trip_id"]
        for trip in trips
        if trip.get("service_id") and _service_active_on_date(trip["service_id"], query_date)
    }

    by_line_direction = {}
    for row in stop_times:
        if row.get("stop_id") != query_stop_id:
            continue
        trip_id = row.get("trip_id")
        if trip_id not in valid_trip_ids:
            continue
        trip = trip_by_id.get(trip_id)
        if not trip:
            continue

        route = route_by_id.get(trip.get("route_id", ""), {})
        line = route.get("route_short_name") or trip.get("route_id")
        direction = trip.get("trip_headsign", "")
        departure_time = row.get("departure_time")
        if not departure_time:
            departure_time = row.get("arrival_time", "")

        key = (line, direction)
        by_line_direction.setdefault(key, []).append(departure_time)

    schedule = []
    for (line, direction), times in by_line_direction.items():
        sorted_times = sorted(times, key=_parse_gtfs_time)
        schedule.append({
            "line": line,
            "direction": direction,
            "times": sorted_times,
        })
    schedule.sort(key=lambda v: (v["line"], v["direction"]))

    return {
        "success": True,
        "stop_id": stop_id,
        "stop_name": stop_name,
        "departures": schedule,
    }


@app.get("/api/schedule/{system}/{stop_id:path}")
async def api_get_schedule(system: str, stop_id: str, day: Optional[str] = None):
    day_key = day or "weekday"
    if system == "mld":
        date_value = _get_representative_date_for_schedule_day(day_key).strftime("%Y-%m-%d")
        result = _get_mld_schedule(stop_id, date_value)
        result["day"] = day_key
        result["day_label"] = _get_day_label(day_key)
        return result
    if system == "wieliczka":
        try:
            return await _get_wieliczka_schedule_for_stop(stop_id, day_key)
        except Exception:
            raise HTTPException(status_code=500, detail="Błąd przy generowaniu rozkładu Wieliczki")
    raise HTTPException(status_code=404, detail="System nieobsługiwany")


# ─────────────────────────────────────────────
# Odjazdy MPK Kraków
# ─────────────────────────────────────────────
@app.get("/api/mpk/stops")
async def api_get_mpk_stops():
    stops = await get_mpk_stops()
    return {"stops": stops}


@app.get("/api/mpk/departures/{stop_id}")
async def api_get_mpk_departures(stop_id: str):
    deps = await get_mpk_departures(stop_id)

    # Aktualizuj cache linii dla MPK
    rows_for_cache = [(d.get("line", ""), d.get("direction", "")) for d in deps]
    _update_stop_lines("krakow", stop_id, rows_for_cache)

    return {
        "success": True,
        "stop_id": stop_id,
        "stop_name": "MPK Kraków",
        "departures": deps,
    }


# ─────────────────────────────────────────────
# Odjazdy Małopolskie Dowozowe
# ─────────────────────────────────────────────
@app.get("/api/mld/stops")
async def api_get_mld_stops():
    stops = get_mld_stops()
    return {"stops": stops}


@app.get("/api/mld/departures/{stop_id:path}")
async def api_get_mld_departures(stop_id: str):
    """Pobiera odjazdy z API kolejemalopolskie.kiedyprzyjedzie.pl"""
    url = f"https://kolejemalopolskie.kiedyprzyjedzie.pl/api/departures/{stop_id}"

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "application/json",
    }

    deps = []
    stop_name = "Przystanek Małopolskie"
    rows_for_cache = []

    try:
        async with httpx.AsyncClient(verify=False, timeout=10) as client:
            r = await client.get(url, headers=headers)
            if r.status_code == 200:
                data = r.json()
                stop_name = data.get("station_name", stop_name)
                directions_map = data.get("directions", {})
                rows = data.get("rows", [])

                for row in rows:
                    line = row.get("line_name", "")
                    if not line:
                        continue

                    direction_id = str(row.get("direction_id", ""))
                    direction = directions_map.get(direction_id, "")

                    if row.get("at_stop"):
                        time_raw = "Odjeżdża"
                    else:
                        time_raw = row.get("time", "")

                    deps.append({
                        "line": line,
                        "direction": direction,
                        "timeRaw": time_raw,
                        "type": "mld",
                        "canceled": row.get("canceled", False),
                        "is_estimated": row.get("is_estimated", False),
                        "time_diff": row.get("time_diff", 0) or 0,
                        "static_time": row.get("static_time", "") or "",
                        "departure_seconds": row.get("departure"),
                        "vehicle_type": row.get("vehicle_type", 0),
                        "vehicle_attributes": row.get("vehicle_attributes", []),
                        "platform": row.get("platform", ""),
                    })
                    rows_for_cache.append((line, direction))

                # Aktualizuj cache linii
                _update_stop_lines("mld", stop_id, rows_for_cache)
            else:
                print(f"MLD departures API error: status {r.status_code} for stop {stop_id}")
    except Exception as e:
        print(f"Error fetching MLD departures for stop {stop_id}: {e}")

    return {
        "success": True,
        "stop_id": stop_id,
        "stop_name": stop_name,
        "departures": deps,
    }


# ─────────────────────────────────────────────
# Line schedule endpoint
# ─────────────────────────────────────────────
@app.get("/api/line/{line_id}")
async def api_get_line_schedule(line_id: str):
    """Get schedule for a specific Wieliczka line by line ID."""
    result = _get_wieliczka_line_schedule(line_id)
    if not result:
        raise HTTPException(status_code=404, detail="Nie znaleziono rozkładu dla tej linii")
    return result


# ─────────────────────────────────────────────
# Static files
# ─────────────────────────────────────────────
app.mount("/static", StaticFiles(directory="static"), name="static")
app.mount("/timetables", StaticFiles(directory="wieliczka_timetables"), name="timetables")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host="127.0.0.1", port=8000, reload=True)
