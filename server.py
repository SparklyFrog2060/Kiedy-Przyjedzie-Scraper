import os
import json
import asyncio
import httpx
import time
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
            entry["lines"][line] = set()
        if direction:
            entry["lines"][line].add(direction)
    entry["updated"] = int(time.time())
    # Persist changes so cache survives restarts
    try:
        _save_stop_lines_cache()
    except Exception:
        pass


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
            if not isinstance(stop, list) or len(stop) < 3:
                continue
            stop_id = stop[0]
            simplified_id = stop[1]
            name = stop[2]

            if name not in stops_dict:
                stops_dict[name] = []

            stops_dict[name].append({
                "stopId": str(stop_id),
                "label": f"{simplified_id}",
            })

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
            if not isinstance(stop, list) or len(stop) < 3:
                continue
            stop_id = stop[0]
            simplified_id = stop[1]
            name = stop[2]

            if name not in stops_dict:
                stops_dict[name] = []

            stops_dict[name].append({
                "stopId": str(stop_id),
                "label": f"{simplified_id}",
            })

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
        groups[key]["variants"].append({
            "id": str(stop["id"]),
            "system": "krakow",
            "carrier": "MPK Kraków",
            "label": "",
        })

    for stop in mld:
        key = normalize_stop_name(stop["name"])
        if key not in groups:
            groups[key] = {"name": stop["name"], "variants": []}
        for v in stop["variants"]:
            groups[key]["variants"].append({
                "id": v["stopId"],
                "system": "mld",
                "carrier": "Małopolskie Dowozowe",
                "label": v["label"],
            })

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
# Static files
# ─────────────────────────────────────────────
app.mount("/static", StaticFiles(directory="static"), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host="127.0.0.1", port=8000, reload=True)
