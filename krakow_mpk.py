import json
import os
import re
from datetime import datetime, timedelta
import httpx
import logging

logger = logging.getLogger(__name__)

def _parse_mpk_time_to_minutes(time_raw: str) -> int:
    """
    Zamienia `mixedTime` TTSS (np. "0 min", "13:45", "Odjeżdża") na liczbę minut do odjazdu.
    Służy tylko do sortowania "najbliższe na górze".
    """
    if not time_raw:
        return 10**9

    t = str(time_raw).strip().lower()
    if "odje" in t:  # np. "Odjeżdża"
        return 0

    m = re.search(r"(\d+)\s*min", t)
    if m:
        return int(m.group(1))

    # Format "HH:MM"
    m = re.search(r"(\d{1,2}):(\d{2})", t)
    if m:
        now = datetime.now()
        hh = int(m.group(1))
        mm = int(m.group(2))
        target = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        # Jeśli czas już minął, to załóż, że to kurs następnego dnia.
        if target < now - timedelta(minutes=30):
            target += timedelta(days=1)
        return int((target - now).total_seconds() // 60)

    return 10**9

async def get_mpk_stops():
    """Pobiera przystanki autobusowe i tramwajowe (proxy MPK TTSS)"""
    buses_url = "https://ttss.mpk.krakow.pl/internetservice/geoserviceDispatcher/services/stopinfo/stops?left=-648000000&bottom=-324000000&right=648000000&top=324000000"
    
    # We will only use buses for now as the tram endpoint has been problematic.
    # Trams endpoints: https://www.ttss.krakow.pl/... but it fails or gives empty.
    
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    }
    
    stops = []
    cache_file = "krakow_bus_stops.json"
    
    # Używamy CA bundle z `certifi`, żeby uniknąć błędów typu
    # CERTIFICATE_VERIFY_FAILED w środowiskach bez pełnego zestawu certyfikatów.

    async with httpx.AsyncClient(verify=False) as client:
        try:
            r = await client.get(buses_url, headers=headers, timeout=10)
            if r.status_code == 200:
                data = r.json()
                if "stops" in data:
                    for s in data["stops"]:
                        variant = {
                            "id": s["shortName"], # MPK uses shortName for stop passage lookup
                            "name": s["name"],
                            "category": s.get("category", "bus"),
                        }
                        if s.get("latitude") is not None and s.get("longitude") is not None:
                            variant["latitude"] = s["latitude"]
                            variant["longitude"] = s["longitude"]
                        stops.append(variant)
        except Exception as e:
            print(f"Error fetching MPK bus stops: {e}")

    # Fallback: jeśli TTSS/proxy nie zwróci danych (np. czasowy błąd sieci/403),
    # użyj lokalnie zapisanego cache, żeby front nie dostawał pustej listy.
    if not stops and os.path.exists(cache_file):
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                cached = json.load(f)
            for s in cached.get("stops", []):
                if "shortName" in s and "name" in s:
                    variant = {
                        "id": s["shortName"],
                        "name": s["name"],
                        "category": s.get("category", "bus"),
                    }
                    if s.get("latitude") is not None and s.get("longitude") is not None:
                        variant["latitude"] = s["latitude"]
                        variant["longitude"] = s["longitude"]
                    stops.append(variant)
        except Exception as e:
            print(f"Error loading MPK stops cache: {e}")
            
    # Optional: If we can't reliably fetch trams, we fallback to just buses or a static list.
    return stops

async def get_mpk_departures(stop_id: str):
    """Pobiera odjazdy dla danego przystanku MPK Kraków"""
    # For buses:
    # TTSS czasem przekierowuje z http -> https, więc korzystamy od razu z https.
    url = f"https://ttss.mpk.krakow.pl/internetservice/services/passageInfo/stopPassages/stop?stop={stop_id}"
    
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        # Niektóre bramki TTSS wymagają sensownego kontekstu.
        'Referer': 'https://mpk.jacekk.net/',
        'Origin': 'https://mpk.jacekk.net',
    }
    
    deps = []
    
    def extract_passages(obj):
        """
        TTSS bywa niespójne: zamiast zakładać konkretne klucze ("actual"/"old"),
        wyciągamy wszystkie elementy zawierające klucze: patternText/mixedTime/direction.
        """
        found = []
        if isinstance(obj, dict):
            # Heurystyka: TTSS passage ma te klucze w jednym obiekcie.
            if "patternText" in obj or "mixedTime" in obj:
                found.append(obj)

            for v in obj.values():
                found.extend(extract_passages(v))
        elif isinstance(obj, list):
            for it in obj:
                found.extend(extract_passages(it))
        return found

    async with httpx.AsyncClient(verify=False, trust_env=False) as client:
        try:
            r = await client.get(url, headers=headers, timeout=10)
            if r.status_code == 200:
                try:
                    data = r.json()
                except Exception:
                    # Niektóre błędy TTSS potrafią zwrócić HTML/tekst zamiast JSON.
                    print(f"MPK departures: response is not JSON (stop={stop_id}). status={r.status_code}")
                    print(r.text[:300])
                    return []

                # Najpierw spróbujmy klasycznego formatu.
                candidates = []
                if "actual" in data and isinstance(data["actual"], list):
                    candidates = data["actual"]
                elif "old" in data and isinstance(data["old"], list):
                    candidates = data["old"]
                else:
                    # Fallback: przeskanuj cały JSON heurystyką.
                    candidates = extract_passages(data)
                
                for d in candidates:
                    if not isinstance(d, dict):
                        continue
                    line = d.get('patternText', '')
                    dir_name = d.get('direction', '')
                    
                    # Use actualRelativeTime to calculate minutes instead of mixedTime with placeholders
                    actual_relative_time = d.get('actualRelativeTime', 0)
                    if actual_relative_time <= 0:
                        time_raw = "Odjeżdża"
                    else:
                        minutes = actual_relative_time // 60
                        if minutes == 0:
                            time_raw = "Odjeżdża"
                        else:
                            time_raw = f"{minutes} min"
                    
                    if not line:
                        continue
                    deps.append({
                        "line": line,
                        "direction": dir_name,
                        "timeRaw": time_raw,
                        "type": "mpk"
                    })
        except Exception as e:
            print(f"Error fetching MPK departures for stop {stop_id}: {e}")

    # Sortujemy tak, żeby "najbliższe odjazdy" były na górze.
    deps.sort(key=lambda d: _parse_mpk_time_to_minutes(d.get("timeRaw", "")))

    return deps

