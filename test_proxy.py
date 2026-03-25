import requests

headers = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    'Referer': 'https://mpk.jacekk.net/',
    'Origin': 'https://mpk.jacekk.net'
}
url_tram = "https://mpk.jacekk.net/proxy/tram/internetservice/geoserviceDispatcher/services/stopinfo/stops?left=-648000000&bottom=-324000000&right=648000000&top=324000000"

try:
    r = requests.get(url_tram, headers=headers)
    print("Status:", r.status_code)
    if 'stops' in r.text:
        print("FOUND TRAMS STOPS!")
        with open('krakow_tram_stops.json', 'w') as f:
            f.write(r.text)
    else:
        print("Response Text:", r.text[:200])
except Exception as e:
    print("Error:", e)
