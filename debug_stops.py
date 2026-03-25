import asyncio
from playwright.async_api import async_playwright

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        print("Łączenie z witryną...")
        await page.goto("https://wieliczka.kiedyprzyjedzie.pl/#/?searchbox=on", wait_until="commit")
        
        print("Czekam 15 sekund na render...")
        await asyncio.sleep(15)
        
        await page.screenshot(path="debug_stops.png")
        print("Zapisano screenshot debug_stops.png")
        
        content = await page.content()
        with open("debug_page.html", "w") as f:
            f.write(content)
        print("Zapisano HTML: debug_page.html")
        
        tiles = await page.query_selector_all(".stop-tile")
        print(f"Liczba .stop-tile znalezionych: {len(tiles)}")
        
        if len(tiles) == 0:
            all_classes = await page.evaluate("() => Array.from(document.querySelectorAll('*')).map(el => el.className).filter(c => c).slice(0, 100)")
            print(f"Przykładowe klasy w DOM: {all_classes[:10]}")

        await browser.close()

if __name__ == "__main__":
    asyncio.run(main())
