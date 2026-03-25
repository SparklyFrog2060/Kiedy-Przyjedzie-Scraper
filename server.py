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
    """Pobiera na żywo odjazdy dla danego stop ID."""
    url = f"{BASE_URL}/#/stops/{stop_id}/departures"
    
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        # Otwieramy nowy kontekst bez ładowania zbędnych zasobów by być jak najszybszym
        context = await browser.new_context()
        page = await context.new_page()
        
        # Filtrowanie multimedów
        await page.route("**/*.{png,jpg,jpeg,gif,webp,woff,woff2,ttf,svg}", lambda r: r.abort())
        
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=20_000)
            
            # Czekamy aż lista załaduje się lub pojawi się stan 'brak odjazdów'
            try:
                await page.wait_for_selector(".departure-list__wrapper, .empty-state", timeout=8_000)
                await page.wait_for_timeout(500)  # krótka akomodacja na Vue
            except Exception:
                pass

            departures = await page.evaluate("""() => {
                const results = [];
                const wrappers = document.querySelectorAll('.departure-wrapper');
                
                for (const wrapper of wrappers) {
                    const lineEl = wrapper.querySelector('.departure__signature--number span');
                    const line = lineEl ? lineEl.textContent.trim() : '';

                    const dirEl = wrapper.querySelector('.departure__info__line-direction');
                    const direction = dirEl ? dirEl.textContent.trim() : '';

                    const onlyValueEl = wrapper.querySelector('.departure__time .only-value');
                    const imminentEl = wrapper.querySelector('.departure__time .imminent-text');
                    let timeRaw = '';
                    if (onlyValueEl) {
                        timeRaw = onlyValueEl.textContent.trim();
                    } else if (imminentEl) {
                        timeRaw = imminentEl.textContent.trim();
                    }

                    results.push({ line, direction, timeRaw });
                }
                return results;
            }""")

            # Pobieram jeszcze nazwę samego przystanku ze strony (jeśli istnieje)
            stop_name = await page.evaluate("""() => {
                const stopHeader = document.querySelector('.stop-header__name');
                return stopHeader ? stopHeader.textContent.trim() : null;
            }""")

            await browser.close()
            
            return {
                "success": True,
                "stop_id": stop_id,
                "stop_name": stop_name,
                "departures": departures
            }
            
        except Exception as e:
            await browser.close()
            raise HTTPException(status_code=500, detail=str(e))

# Zamontowanie podfolderu static tak, żeby zaciągał pliki CSS/JS
app.mount("/static", StaticFiles(directory="static"), name="static")

if __name__ == "__main__":
    import uvicorn
    # Odpalamy serwer, jeśli user wywoła `python server.py` bez terminalowego polecenia uvicorn
    uvicorn.run("server:app", host="127.0.0.1", port=8000, reload=True)
