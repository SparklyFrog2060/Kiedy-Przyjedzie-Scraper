# Kiedy Przyjedzie Scraper

Scraper na żywo tablicy odjazdów autobusów ze strony **kiedyprzyjedzie.pl**.  
Używa **Playwright** (headless Chromium) do renderowania strony opartej na Vue.js.

## Instalacja

```bash
pip install -r requirements.txt
playwright install chromium
```

## Użycie skryptów

### 1. scraper.py (pojedynczy przystanek)
```bash
# Jednorazowe pobranie — domyślny przystanek (Wieliczka)
python3 scraper.py

# Dowolny przystanek
python3 scraper.py --url "https://wieliczka.kiedyprzyjedzie.pl/#/stops/2359117:1898445/departures"

# Odświeżaj co 30 sekund
python3 scraper.py --url "..." --interval 30

# Zapisz wynik do JSON
python3 scraper.py --output wyniki.json

# Wypisz surowy JSON
python3 scraper.py --json
```

### 2. scrape_line_j1.py (wszystkie przystanki linii J1)
Ten skrypt pobiera na raz odjazdy dla każdego przystanku linii J1 na całej trasie (w obu kierunkach) i wyszukuje wyłącznie odjazdy tej linii. Przystanki są wewnętrznie zdefiniowane na podstawie aktualnej trasy.

```bash
# Pobranie odjazdów dla obu kierunków
python3 scrape_line_j1.py

# Tylko kierunek do Janowice Szkoła (Kierunek 1)
python3 scrape_line_j1.py --direction 1

# Tylko kierunek do Wieliczka Centrum Dw. (Kierunek 2)
python3 scrape_line_j1.py --direction 2

# Zapisanie wyników dla wszystkich przystanków J1 do pliku
python3 scrape_line_j1.py --output j1_odjazdy.json
```

### 3. get_stops.py (lista wszystkich przystanków w mieście)
```bash
# Pobranie listy przystanków i tras:
python3 get_stops.py
```

## Dane wyjściowe

Dla każdego odjazdu scraper pobiera:

| Pole | Opis |
|---|---|
| `line` | Numer linii (np. `R2`, `J1`) |
| `direction` | Kierunek końcowy |
| `timeRaw` | Czas (`X min`, `HH:MM` lub `Odjeżdża`) |
| `vehicleType` | `bus` lub `minibus` |
| `attributes` | Lista atrybutów pojazdu |
| `href` | Link do szczegółów kursu |

## Jak znaleźć ID przystanku

ID przystanku jest w URL strony, np.:  
`https://wieliczka.kiedyprzyjedzie.pl/#/stops/**2359117:1898445**/departures`

Podmień ID bezpośrednio w argumencie `--url`.
