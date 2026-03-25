"""
Scraper odjazdów dla całej linii J1.
Pobiera odjazdy dla obu kierunków linii J1 na podstawie zdefiniowanej listy przystanków.

Użycie:
    python3 scrape_line_j1.py
    python3 scrape_line_j1.py --direction 1  # tylko kierunek Janowice
    python3 scrape_line_j1.py --direction 2  # tylko kierunek Wieliczka
    python3 scrape_line_j1.py --output j1_departures.json
"""

import argparse
import asyncio
import json
import sys
from datetime import datetime
from playwright.async_api import async_playwright

BASE_URL = "https://wieliczka.kiedyprzyjedzie.pl"

STOPS_J1_DIR1 = [
    {"name": "Wieliczka Centrum Dw.", "id": "2359117:1898445"},
    {"name": "Wieliczka Szyb Daniłowicza", "id": "1832093:1911105"},
    {"name": "Wieliczka Klaśnieńska", "id": "1832092:1898457"},
    {"name": "Wieliczka Sąd", "id": "1832116:1898480"},
    {"name": "Wieliczka Solne Miasto", "id": "1832119:1898481"},
    {"name": "Wieliczka ul.J.Jedynaka", "id": "2359131:1898454"},
    {"name": "Grabówki Żłobek", "id": "2359034:1898242"},
    {"name": "Grabówki Krzyżówka", "id": "2359033:1898233"},
    {"name": "Siercza Zbiorniki", "id": "2359095:1898385"},
    {"name": "Siercza Stacja Paliw", "id": "1832025:1898570"},
    {"name": "Siercza Sosna", "id": "2359094:1898390"},
    {"name": "Siercza Sklep", "id": "2359093:1898391"},
    {"name": "Koźmice Wielkie Kopce", "id": "2359055:1898384"},
    {"name": "Koźmice Wielkie Stara Poczta", "id": "2359057:1898306"},
    {"name": "Janowice Wilga", "id": "1831919:1898263"},
    {"name": "Janowice Dwór", "id": "1831924:1898268"},
    {"name": "Janowice Pod Szkołą", "id": "1831929:1898274"},
    {"name": "Janowice Szkoła", "id": "1831930:1898275"}
]

STOPS_J1_DIR2 = [
    {"name": "Janowice Szkoła", "id": "1831930:1898276"},
    {"name": "Janowice Szwaby", "id": "1831921:1898265"},
    {"name": "Janowice Granica", "id": "1831927:1898270"},
    {"name": "Janowice Panciawa I", "id": "2359046:1898272"},
    {"name": "Rzeszotary Panciawa", "id": "1832010:1898507"},
    {"name": "Janowice Panciawa I", "id": "2359046:1898273"},
    {"name": "Janowice Granica", "id": "1831927:1898271"},
    {"name": "Janowice Bałówka I", "id": "2359044:1898266"},
    {"name": "Janowice Bałówka II", "id": "2359045:1898267"},
    {"name": "Janowice Karczma", "id": "1831925:1898269"},
    {"name": "Koźmice Wielkie Podjanowice", "id": "2359056:1898264"},
    {"name": "Koźmice Wielkie Stara Poczta", "id": "2359057:1898291"},
    {"name": "Koźmice Wielkie Kopce", "id": "2359055:1898383"},
    {"name": "Siercza Sklep", "id": "2359093:1898392"},
    {"name": "Siercza Sosna", "id": "2359094:1898389"},
    {"name": "Siercza Zbiorniki", "id": "2359095:1898386"},
    {"name": "Grabówki Krzyżówka", "id": "2359033:1898234"},
    {"name": "Grabówki Żłobek", "id": "2359034:1898241"},
    {"name": "Wieliczka ul.J.Jedynaka", "id": "2359131:1898453"},
    {"name": "Wieliczka Solne Miasto", "id": "1832119:1898482"},
    {"name": "Wieliczka Sąd", "id": "1832116:1898479"},
    {"name": "Wieliczka Klaśnieńska", "id": "1832092:1898458"},
    {"name": "Wieliczka Centrum Dw.", "id": "2359117:1898444"}
]


async def scrape_stop(page, stop_name: str, stop_id: str) -> dict:
    url = f"{BASE_URL}/#/stops/{stop_id}/departures"
    result = {
        "stop_name": stop_name,
        "stop_id": stop_id,
        "url": url,
        "error": None,
        "departures": []
    }
    
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=20_000)
        
        # Czekamy aż załaduje się kontener albo brak odjazdów
        try:
            await page.wait_for_selector(".departure-list__wrapper, .empty-state", timeout=8_000)
            await page.wait_for_timeout(800)  # na Vue.js render
        except Exception:
            # Jeśli selector się nie pokaże, próbujemy dalej, może coś jest w DOM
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
                const imminentTextEl = wrapper.querySelector('.departure__time .imminent-text');
                let timeRaw = '';
                if (onlyValueEl) {
                    timeRaw = onlyValueEl.textContent.trim();
                } else if (imminentTextEl) {
                    timeRaw = imminentTextEl.textContent.trim();
                }

                results.push({ line, direction, timeRaw });
            }
            return results;
        }""")
        
        # Filtrujemy tylko odjazdy linii J1 żeby nie śmiecić innymi autobusami (opcjonalnie)
        # result["departures"] = [d for d in departures if d['line'] == 'J1']
        
        # Zostawmy wszystkie odjazdy z tego przystanku, albo filtrujmy do J1:
        result["departures"] = departures

    except Exception as e:
        result["error"] = str(e)
        
    return result


def print_results(dir_name: str, results: list):
    print(f"\n=== Kierunek: {dir_name} ===")
    for res in results:
        name = res['stop_name']
        err = res.get('error')
        if err:
            print(f"  [!] {name:<30} | BŁĄD: {err}")
            continue
            
        deps = res.get('departures', [])
        # Znajdźmy tylko odjazdy J1 dla czytelności
        j1_deps = [d for d in deps if d['line'] == 'J1']
        
        if not j1_deps:
            print(f"  [-] {name:<30} | brak odjazdów J1 (całkowicie: {len(deps)})")
        else:
            times = ", ".join([d['timeRaw'] for d in j1_deps])
            print(f"  [+] {name:<30} | J1: {times}")


async def main() -> None:
    parser = argparse.ArgumentParser(description="Scraper linii J1")
    parser.add_argument("--direction", type=int, choices=[1, 2, 0], default=0,
                        help="1: do Janowic, 2: do Wieliczki, 0: oba kierunki")
    parser.add_argument("--output", default=None, help="Zapisz do JSON")
    args = parser.parse_args()

    # Zbieranie przystanków do sprawdzenia
    tasks_to_run = []
    if args.direction in [0, 1]:
        tasks_to_run.append(("Wieliczka -> Janowice Szkoła", STOPS_J1_DIR1))
    if args.direction in [0, 2]:
        tasks_to_run.append(("Janowice Szkoła -> Wieliczka Centrum", STOPS_J1_DIR2))

    all_data = {}

    print("Uruchamianie przeglądarki...")
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        # Blokuj obrazki żeby przyspieszyć pobieranie
        await page.route("**/*.{png,jpg,jpeg,gif,webp,woff,woff2,ttf,svg}", lambda r: r.abort())

        for dir_name, stops in tasks_to_run:
            print(f"\nPobieranie kierunku: {dir_name} ({len(stops)} przystanków)")
            dir_results = []
            
            for i, stop in enumerate(stops):
                print(f"    Sprawdzanie {i+1}/{len(stops)}: {stop['name']} ...", end="\r", flush=True)
                res = await scrape_stop(page, stop['name'], stop['id'])
                dir_results.append(res)
                await asyncio.sleep(0.3)  # Leciutkie opóźnienie dla bycia miłym dla serwera
                
            print(f"    Zakończono pobieranie: {dir_name} " + " "*20)
            all_data[dir_name] = dir_results
            print_results(dir_name, dir_results)

        await browser.close()
        
    if args.output:
        out_data = {
            "scraped_at": datetime.now().isoformat(),
            "routes": all_data
        }
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(out_data, f, ensure_ascii=False, indent=2)
        print(f"\nZapisano pełne dane do {args.output}")

if __name__ == "__main__":
    asyncio.run(main())
