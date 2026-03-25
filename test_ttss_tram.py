import requests
import json

headers = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
}

urls = [
    "http://www.ttss.krakow.pl/internetservice/geoserviceDispatcher/services/stopinfo/stops?left=-648000000&bottom=-324000000&right=648000000&top=324000000",
    "https://www.ttss.krakow.pl/internetservice/geoserviceDispatcher/services/stopinfo/stops?left=-648000000&bottom=-324000000&right=648000000&top=324000000",
    "http://ttss.krakow.pl/internetservice/geoserviceDispatcher/services/stopinfo/stops?left=-648000000&bottom=-324000000&right=648000000&top=324000000",
    "https://ttss.krakow.pl/internetservice/geoserviceDispatcher/services/stopinfo/stops?left=-648000000&bottom=-324000000&right=648000000&top=324000000"
]

for url in urls:
    try:
        r = requests.get(url, headers=headers, timeout=5, allow_redirects=True)
        print(f"URL: {url} -> Status: {r.status_code}")
        if r.status_code == 200:
            if 'stops' in r.text:
                print("FOUND STOPS!")
                with open('krakow_tram_stops.json', 'w') as f:
                    f.write(r.text)
                break
    except Exception as e:
        print(f"URL: {url} -> Error: {e}")
