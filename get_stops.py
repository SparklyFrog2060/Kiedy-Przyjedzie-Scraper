"""
Scraper wszystkich przystanków z Kiedy Przyjedzie.

Etap 1: Pobiera listę wszystkich przystanków ze strony wyszukiwarki.
Etap 2 (opcjonalnie): Dla każdego przystanku pobiera aktualne odjazdy.

Użycie:
    python3 get_stops.py                        # lista przystanków → stops.json
    python3 get_stops.py --departures           # + odjazdy → stops_with_departures.json
    python3 get_stops.py --output moje.json
    python3 get_stops.py --base-url "https://wieliczka.kiedyprzyjedzie.pl"
"""

import argparse
import asyncio
import json
import sys
from datetime import datetime

from playwright.async_api import async_playwright

BASE_URL = "https://wieliczka.kiedyprzyjedzie.pl"
SEARCH_URL = BASE_URL + "/#/?searchbox=on"


async def get_all_stops(base_url: str) -> list[dict]:
    """Otwiera stronę wyszukiwarki i zbiera wszystkie przystanki z DOM."""
    search_url = base_url + "/#/?searchbox=on"
    print(f"[1/2] Pobieram listę przystanków z {search_url} ...", flush=True)

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        await page.route("**/*.{png,jpg,jpeg,gif,webp,woff,woff2,ttf}", lambda r: r.abort())
        await page.goto(search_url, wait_until="domcontentloaded", timeout=45_000)

        # Czekaj na załadowanie listy przystanków
        await page.wait_for_selector(".stop-tile", timeout=30_000)
        # Krótkie opóźnienie, żeby Vue wyrenderował wszystko
        await page.wait_for_timeout(2_000)

        stops = await page.evaluate("""(baseUrl) => {
            const tiles = document.querySelectorAll('.stop-tile');
            const results = [];
            for (const tile of tiles) {
                // Nazwa przystanku
                const nameEl = tile.querySelector('.stop-tile__name p');
                const name = nameEl ? nameEl.textContent.trim() : '';

                // Zbierz wszystkie linki /departures (mogą być różne kierunki)
                const links = tile.querySelectorAll('a.stop-tile__designator');
                const variants = [];
                for (const link of links) {
                    const href = link.getAttribute('href');
                    if (!href) continue;
                    // href wygląda: #/stops/ID/departures
                    const match = href.match(/#\\/stops\\/([^/]+)\\/departures/);
                    const stopId = match ? match[1] : null;
                    const label = link.querySelector('span') ? link.querySelector('span').textContent.trim() : '';
                    variants.push({
                        stopId,
                        label,
                        href,
                        departuresUrl: baseUrl + '/' + href
                    });
                }

                if (name) results.push({ name, variants });
            }
            return results;
        }""", base_url)

        await browser.close()

    print(f"    Znaleziono {len(stops)} przystanków.", flush=True)
    return stops


async def get_departures_for_stop(page, base_url: str, stop_id: str) -> list[dict]:
    """Pobiera odjazdy dla konkretnego stop_id (reużywa strony)."""
    url = f"{base_url}/#/stops/{stop_id}/departures"
    try:
        await page.goto(url, wait_until="networkidle", timeout=20_000)
        await page.wait_for_selector(".departure-list__wrapper", timeout=10_000)
        await page.wait_for_timeout(800)

        departures = await page.evaluate("""() => {
            const results = [];
            for (const wrapper of document.querySelectorAll('.departure-wrapper')) {
                const lineEl = wrapper.querySelector('.departure__signature--number span');
                const line = lineEl ? lineEl.textContent.trim() : '';
                const dirEl = wrapper.querySelector('.departure__info__line-direction');
                const direction = dirEl ? dirEl.textContent.trim() : '';
                const onlyValueEl = wrapper.querySelector('.departure__time .only-value');
                const imminentEl = wrapper.querySelector('.departure__time .imminent-text');
                const timeRaw = onlyValueEl
                    ? onlyValueEl.textContent.trim()
                    : (imminentEl ? imminentEl.textContent.trim() : '');
                const vehicleIcon = wrapper.querySelector('.departure__signature__icons--vehicle');
                const vehicleType = vehicleIcon && vehicleIcon.classList.contains('kp-ico-minibus')
                    ? 'minibus' : 'bus';
                results.push({ line, direction, timeRaw, vehicleType });
            }
            return results;
        }""")
        return departures
    except Exception as exc:
        return [{"error": str(exc)}]


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Pobiera listę wszystkich przystanków z Kiedy Przyjedzie"
    )
    parser.add_argument(
        "--base-url",
        default=BASE_URL,
        help=f"Bazowy URL serwisu (domyślnie: {BASE_URL})",
    )
    parser.add_argument(
        "--departures",
        action="store_true",
        help="Pobierz też aktualne odjazdy dla każdego przystanku",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Plik wyjściowy JSON (domyślnie: stops.json lub stops_with_departures.json)",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.5,
        help="Opóźnienie między zapytaniami w sekundach (domyślnie: 0.5)",
    )
    args = parser.parse_args()

    stops = await get_all_stops(args.base_url)

    if args.departures:
        print(f"[2/2] Pobieram odjazdy dla {len(stops)} przystanków...", flush=True)

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.route("**/*.{png,jpg,jpeg,gif,webp,woff,woff2,ttf}", lambda r: r.abort())

            for i, stop in enumerate(stops):
                for variant in stop["variants"]:
                    stop_id = variant.get("stopId")
                    if not stop_id:
                        continue
                    print(
                        f"    [{i+1}/{len(stops)}] {stop['name']} (id={stop_id})",
                        end="\r",
                        flush=True,
                    )
                    variant["departures"] = await get_departures_for_stop(
                        page, args.base_url, stop_id
                    )
                    await asyncio.sleep(args.delay)

            await browser.close()
        print()  # nowa linia po \r

        default_output = "stops_with_departures.json"
    else:
        default_output = "stops.json"

    output_path = args.output or default_output

    result = {
        "scraped_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "base_url": args.base_url,
        "total_stops": len(stops),
        "stops": stops,
    }

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print(f"\nGotowe! Zapisano {len(stops)} przystanków do: {output_path}")

    # Podgląd pierwszych kilku przystanków w terminalu
    print("\nPierwsze 5 przystanków:")
    for stop in stops[:5]:
        ids = ", ".join(v["stopId"] for v in stop["variants"] if v.get("stopId"))
        print(f"  {stop['name']:35s}  [{ids}]")


if __name__ == "__main__":
    asyncio.run(main())
