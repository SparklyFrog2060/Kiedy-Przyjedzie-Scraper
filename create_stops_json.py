import json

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

def consolidate():
    combined = {}
    
    for s in STOPS_J1_DIR1:
        name = s["name"]
        if name not in combined:
            combined[name] = []
        combined[name].append({"stopId": s["id"], "label": "J1 -> Janowice", "href": f"#/stops/{s['id']}/departures"})
        
    for s in STOPS_J1_DIR2:
        name = s["name"]
        if name not in combined:
            combined[name] = []
        # Unikamy duplikatów o tym samym ID, ale J1 często ma inne ID dla tej samej nazwy (przeciwne strony ulicy)
        combined[name].append({"stopId": s["id"], "label": "J1 -> Wieliczka", "href": f"#/stops/{s['id']}/departures"})
        
    output = []
    for name, variants in combined.items():
        output.append({"name": name, "variants": variants})
        
    result = {
        "stops": output
    }
    
    with open("stops.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print("Zapisano stops.json")

if __name__ == "__main__":
    consolidate()
