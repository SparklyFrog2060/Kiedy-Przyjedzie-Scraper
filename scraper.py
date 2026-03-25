"""
Scraper dla strony Kiedy Przyjedzie
Pobiera na żywo tablicę odjazdów z wybranego przystanku.

Użycie:
    python scraper.py
    python scraper.py --url "https://wieliczka.kiedyprzyjedzie.pl/#/stops/2359117:1898445/departures"
    python scraper.py --url "..." --interval 30   # odświeżaj co 30 sekund
    python scraper.py --url "..." --output wyniki.json
"""

import argparse
import asyncio
import json
import sys
from datetime import datetime
from playwright.async_api import async_playwright

DEFAULT_URL = "https://wieliczka.kiedyprzyjedzie.pl/#/stops/2359117:1898445/departures"


async def scrape_departures(url: str) -> list[dict]:
    """Otwiera stronę przystanku i zwraca listę odjazdów."""
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()

        # Blokuj zasoby których nie potrzebujemy (przyspiesza ładowanie)
        await page.route("**/*.{png,jpg,jpeg,gif,webp,woff,woff2,ttf}", lambda r: r.abort())

        await page.goto(url, wait_until="networkidle", timeout=30_000)

        # Czekaj aż załaduje się lista odjazdów
        await page.wait_for_selector(".departure-list__wrapper", timeout=15_000)
        # Dodatkowe chwilę na pełne wyrenderowanie Vue
        await page.wait_for_timeout(1_500)

        departures = await page.evaluate("""() => {
            const results = [];
            const wrappers = document.querySelectorAll('.departure-wrapper');

            for (const wrapper of wrappers) {
                // Numer linii
                const lineEl = wrapper.querySelector('.departure__signature--number span');
                const line = lineEl ? lineEl.textContent.trim() : '';

                // Kierunek
                const dirEl = wrapper.querySelector('.departure__info__line-direction');
                const direction = dirEl ? dirEl.textContent.trim() : '';

                // Czas — może być "X min", godzina "HH:MM" lub "Odjeżdża"
                const onlyValueEl = wrapper.querySelector('.departure__time .only-value');
                const imminentTextEl = wrapper.querySelector('.departure__time .imminent-text');
                let timeRaw = '';
                if (onlyValueEl) {
                    timeRaw = onlyValueEl.textContent.trim();
                } else if (imminentTextEl) {
                    timeRaw = imminentTextEl.textContent.trim();  // "Odjeżdża"
                }

                // Typ pojazdu (bus / minibus)
                const vehicleIcon = wrapper.querySelector('.departure__signature__icons--vehicle');
                let vehicleType = 'bus';
                if (vehicleIcon) {
                    if (vehicleIcon.classList.contains('kp-ico-minibus')) {
                        vehicleType = 'minibus';
                    }
                }

                // Atrybuty (niskopodłogowy, klimatyzacja, automat biletowy)
                const attributes = [];
                const attrEls = wrapper.querySelectorAll('.departure__info__attributes .hidden-visually');
                for (const el of attrEls) {
                    const text = el.textContent.trim();
                    if (text) attributes.push(text);
                }

                // Link do szczegółów kursu
                const linkEl = wrapper.querySelector('a.departure');
                const href = linkEl ? linkEl.getAttribute('href') : null;

                results.push({ line, direction, timeRaw, vehicleType, attributes, href });
            }
            return results;
        }""")

        # Nazwa przystanku (jeśli widoczna na stronie)
        stop_name = await page.evaluate("""() => {
            const el = document.querySelector('.stop-header__name, .stop-name, h1, .header__title');
            return el ? el.textContent.trim() : null;
        }""")

        await browser.close()

    scraped_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return {
        "stop_name": stop_name,
        "url": url,
        "scraped_at": scraped_at,
        "count": len(departures),
        "departures": departures,
    }


def print_table(data: dict) -> None:
    """Wyświetla odjazdy w czytelnej tabeli w terminalu."""
    print()
    print("=" * 65)
    print(f"  Przystanek : {data['stop_name'] or '(brak nazwy)'}")
    print(f"  Pobrano    : {data['scraped_at']}")
    print(f"  Odjazdów   : {data['count']}")
    print("=" * 65)
    print(f"  {'Linia':<6}  {'Kierunek':<30}  {'Czas':<10}  {'Typ'}")
    print("-" * 65)
    for dep in data["departures"]:
        print(
            f"  {dep['line']:<6}  {dep['direction']:<30}  {dep['timeRaw']:<10}  {dep['vehicleType']}"
        )
    print("=" * 65)
    print()


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Scraper odjazdów autobusów z Kiedy Przyjedzie"
    )
    parser.add_argument(
        "--url",
        default=DEFAULT_URL,
        help="URL przystanku (domyślnie Wieliczka 2359117:1898445)",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=0,
        help="Odświeżaj co N sekund (0 = jednorazowe pobranie)",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Zapisz wynik do pliku JSON (np. wyniki.json)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Wypisz surowy JSON zamiast tabeli",
    )
    args = parser.parse_args()

    run_count = 0
    while True:
        run_count += 1
        try:
            data = await scrape_departures(args.url)

            if args.json:
                print(json.dumps(data, ensure_ascii=False, indent=2))
            else:
                print_table(data)

            if args.output:
                with open(args.output, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
                print(f"  Zapisano do: {args.output}")

        except Exception as exc:
            print(f"\n[BŁĄD] {exc}", file=sys.stderr)

        if args.interval <= 0:
            break

        print(f"  Następne odświeżenie za {args.interval} s... (Ctrl+C aby przerwać)")
        await asyncio.sleep(args.interval)


if __name__ == "__main__":
    asyncio.run(main())
