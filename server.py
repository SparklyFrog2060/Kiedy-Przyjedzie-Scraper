import os
import json
import asyncio
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import List, Optional
from playwright.async_api import async_playwright
from krakow_mpk import get_mpk_stops, get_mpk_departures

app = FastAPI(title="Kiedy Przyjedzie API")

BASE_URL = "https://wieliczka.kiedyprzyjedzie.pl"
STOPS_FILE = "stops.json"

# Endpoint podający index.html z podfolderu 'static'
@app.get("/")
def read_root():
    return FileResponse(os.path.join("static", "index.html"))

@app.get("/api/stops")
async def get_stops():
    """Zwraca listę wszystkich przystanków."""
    if os.path.exists(STOPS_FILE):
        with open(STOPS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data
    return {"stops": []}

@app.get("/api/line/{line_id}")
async def get_line_schedule(line_id: str):
    """Zwraca statyczny rozkład jazdy dla danej linii."""
    filename = f"line_{line_id.lower()}.json"
    if os.path.exists(filename):
        with open(filename, "r", encoding="utf-8") as f:
            return json.load(f)
    raise HTTPException(status_code=404, detail=f"Rozkład dla linii {line_id} nie został odnaleziony.")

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

@app.get("/api/departures/{stop_id}")
async def get_departures(stop_id: str):
    """Pobiera odjazdy bezpośrednio z API Wieliczki (bez przeglądarki)."""
    import httpx
    
    # Ukryty endpoint API, z którego korzysta strona Wieliczki
    api_url = f"https://wieliczka.kiedyprzyjedzie.pl/api/stops/{stop_id}/departures"
    
    try:
        async with httpx.AsyncClient() as client:
            # Udajemy przeglądarkę, żeby nas nie zablokowali
            headers = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 15_0 like Mac OS X)"}
            response = await client.get(api_url, headers=headers, timeout=10.0)
            
            if response.status_code != 200:
                raise HTTPException(status_code=response.status_code, detail="Błąd API Wieliczki")
            
            data = response.json()
            
            # Mapujemy dane z JSONa na Twój format
            departures = []
            for dep in data.get("departures", []):
                departures.append({
                    "line": dep.get("line_name"),
                    "direction": dep.get("direction"),
                    "timeRaw": dep.get("time_text") # Np. "5 min" lub "12:30"
                })
                
            return {
                "success": True,
                "stop_id": stop_id,
                "stop_name": data.get("stop_name", "Przystanek"),
                "departures": departures
            }
            
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Błąd połączenia: {str(e)}")

# Zamontowanie podfolderu static tak, żeby zaciągał pliki CSS/JS
app.mount("/static", StaticFiles(directory="static"), name="static")

if __name__ == "__main__":
    import uvicorn
    # Odpalamy serwer, jeśli user wywoła `python server.py` bez terminalowego polecenia uvicorn
    uvicorn.run("server:app", host="127.0.0.1", port=8000, reload=True)
