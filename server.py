import os
import json
import asyncio
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import List, Optional
from krakow_mpk import get_mpk_stops, get_mpk_departures

# Cache loaded stops
wieliczka_stops_cache = None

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
                "label": f"ID: {simplified_id}"
            })
            
        formatted_stops = []
        for name, variants in stops_dict.items():
            formatted_stops.append({
                "name": name,
                "variants": variants
            })
            
        wieliczka_stops_cache = formatted_stops
        return wieliczka_stops_cache
    except Exception as e:
        print(f"Error loading Wieliczka stops: {e}")
        return []

app = FastAPI(title="Kiedy Przyjedzie API")

# Endpoint podający index.html z podfolderu 'static'
@app.get("/")
def read_root():
    return FileResponse(os.path.join("static", "index.html"))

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
                    
                    # Mapuj direction_id na nazwę kierunku
                    direction_id = str(row.get("direction_id", ""))
                    direction = directions_map.get(direction_id, "")
                    
                    # Czas: at_stop → "Odjeżdża", inaczej pole "time"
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

@app.get("/api/mpk/stops")
async def api_get_mpk_stops():
    stops = await get_mpk_stops()
    return {"stops": stops}

@app.get("/api/mpk/departures/{stop_id}")
async def api_get_mpk_departures(stop_id: str):
    deps = await get_mpk_departures(stop_id)
    return {
        "success": True,
        "stop_id": stop_id,
        "stop_name": "MPK Kraków",
        "departures": deps
    }


# Zamontowanie podfolderu static tak, żeby zaciągał pliki CSS/JS
app.mount("/static", StaticFiles(directory="static"), name="static")

if __name__ == "__main__":
    import uvicorn
    # Odpalamy serwer, jeśli user wywoła `python server.py` bez terminalowego polecenia uvicorn
    uvicorn.run("server:app", host="127.0.0.1", port=8000, reload=True)

