import urllib.request, json
import sys
import io

# Fix console encoding for Polish characters
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

# Get live departures to see stop name
r = urllib.request.urlopen('http://127.0.0.1:8000/api/departures/2359056:1898264', timeout=10)
data = json.loads(r.read())
print('Stop name:', data.get('stop_name'))
print('Lines:', len(data.get('departures',[])))
for d in data.get('departures',[]):
    print(' ', d.get('line'), '->', d.get('direction'))

# Try schedule endpoint
print('\nSchedule:')
r2 = urllib.request.urlopen('http://127.0.0.1:8000/api/schedule/wieliczka/2359056:1898264?day=weekday', timeout=10)
data2 = json.loads(r2.read())
print('Stop name:', data2.get('stop_name'))
print('Departures:', len(data2.get('departures',[])))
for d in data2.get('departures',[]):
    print(' ', d.get('line'), '->', d.get('direction'), 'times:', len(d.get('times',[])))
