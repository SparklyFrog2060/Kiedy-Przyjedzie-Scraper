const searchInput = document.getElementById('stopSearch');
const searchResults = document.getElementById('searchResults');
const spinner = document.getElementById('searchSpinner');
const errorBanner = document.getElementById('errorBanner');

const welcomeState = document.getElementById('welcomeState');
const departuresBoard = document.getElementById('departuresBoard');
const lineView = document.getElementById('lineView');

const currentStopName = document.getElementById('currentStopName');
const currentStopId = document.getElementById('currentStopId');
const departuresList = document.getElementById('departuresList');
const loadingSkeleton = document.getElementById('loadingSkeleton');
const countdownEl = document.getElementById('countdown');

const lineScheduleList = document.getElementById('lineScheduleList');
const dirToggle = document.getElementById('dirToggle');
const viewLineBadge = document.getElementById('viewLineBadge');
const viewLineName = document.getElementById('viewLineName');

let allStops = [];
let krakowStops = [];
let currentSystem = 'wieliczka';
let currentStop = null;
let currentLineData = null;
let currentDirectionIdx = 0;
let currentHighlightLine = null;
let refreshInterval = null;
let countdownInterval = null;
let secondsLeft = 30;

function getDayKey() {
    const day = new Date().getDay();
    return (day === 0 || day === 6) ? 'sat' : 'mon-fri';
}

async function fetchStops() {
    try {
        const res = await fetch('/api/stops');
        if (!res.ok) return;
        const data = await res.json();
        data.stops.forEach(stop => {
            stop.variants.forEach(v => {
                allStops.push({ name: stop.name, id: v.stopId, label: v.label || '' });
            });
        });
    } catch (err) { console.error(err); }
}

async function fetchKrakowStops() {
    try {
        const res = await fetch('/api/mpk/stops');
        if (!res.ok) return;
        const data = await res.json();
        krakowStops = data.stops;
    } catch (err) { console.error(err); }
}

searchInput.addEventListener('input', (e) => {
    const query = e.target.value.trim().toLowerCase();
    searchResults.innerHTML = '';
    if (query.length < 1) { searchResults.style.display = 'none'; return; }

    const wieliczkaResults = [];
    const krakowResults = [];

    // Wieliczka: linie + przystanki
    if ("j1".includes(query)) wieliczkaResults.push({ type: 'line', system: 'wieliczka', name: 'Linia J1', id: 'J1', sub: 'Wieliczka - Janowice' });
    if ("r2".includes(query)) wieliczkaResults.push({ type: 'line', system: 'wieliczka', name: 'Linia R2', id: 'R2', sub: 'Wieliczka - Jankówka' });
    if ("g4".includes(query)) wieliczkaResults.push({ type: 'line', system: 'wieliczka', name: 'Linia G4', id: 'G4', sub: 'Wieliczka - Brzegi' });
    if ("b2".includes(query)) wieliczkaResults.push({ type: 'line', system: 'wieliczka', name: 'Linia B2', id: 'B2', sub: 'Wieliczka - Grabie - Brzegi' });

    const wieliczkaStopMatches = allStops
        .filter(s => s.name.toLowerCase().includes(query))
        .slice(0, 15);
    wieliczkaStopMatches.forEach(s => {
        wieliczkaResults.push({ type: 'stop', system: 'wieliczka', name: s.name, id: s.id, sub: s.label });
    });

    // Kraków: (na razie) tylko przystanki MPK
    const krakowStopMatches = krakowStops
        .filter(s => s.name.toLowerCase().includes(query))
        .slice(0, 15);
    krakowStopMatches.forEach(s => {
        krakowResults.push({ type: 'stop', system: 'krakow', name: s.name, id: s.id, sub: "MPK Kraków" });
    });

    const renderSection = (title, items) => {
        if (!items.length) return;

        const heading = document.createElement('li');
        heading.className = 'res-section-heading';
        heading.textContent = title;
        searchResults.appendChild(heading);

        items.forEach(res => {
            const li = document.createElement('li');
            li.className = res.type === 'line' ? 'res-line' : '';
            li.innerHTML = `
                <div class="res-type-badge ${res.type === 'line' ? 'badge-line' : 'badge-stop'}">
                    ${res.type === 'line' ? 'LINIA' : 'STOP'}
                </div>
                <div class="res-info">
                    <span class="res-name">${res.name}</span>
                    <span class="res-sub">${res.sub || res.id}</span>
                </div>
            `;
            li.addEventListener('click', () => {
                if (res.type === 'line') selectLine(res.id);
                else selectStop(res);
            });
            searchResults.appendChild(li);
        });
    };

    renderSection('Wieliczka', wieliczkaResults);
    renderSection('MPK Kraków', krakowResults);

    searchResults.style.display = (wieliczkaResults.length + krakowResults.length) > 0 ? 'block' : 'none';
});

function hideAllViews() {
    welcomeState.style.display = 'none';
    departuresBoard.style.display = 'none';
    lineView.style.display = 'none';
    if(refreshInterval) clearInterval(refreshInterval);
    if(countdownInterval) clearInterval(countdownInterval);
}

async function selectLine(lineId) {
    currentSystem = 'wieliczka';
    hideAllViews();
    lineView.style.display = 'block';
    searchInput.value = '';
    searchResults.style.display = 'none';
    currentHighlightLine = lineId;
    currentDirectionIdx = 0; // Reset direction when switching lines

    try {
        const res = await fetch(`/api/line/${lineId.toLowerCase()}`);
        if (!res.ok) throw new Error("Nie znaleziono rozkładu linii.");
        currentLineData = await res.json();
        renderLineSchedule();
    } catch (err) { showError(err.message); }
}

function renderLineSchedule() {
    viewLineBadge.textContent = currentLineData.line;
    viewLineBadge.style.background = currentLineData.carrier_color || "#05f234";
    viewLineBadge.style.color = "#000";
    viewLineName.textContent = currentLineData.name;

    dirToggle.innerHTML = '';
    currentLineData.directions.forEach((dir, idx) => {
        const btn = document.createElement('button');
        btn.className = `dir-btn ${idx === currentDirectionIdx ? 'active' : ''}`;
        btn.textContent = dir.name.split('→')[1] || dir.name;
        btn.addEventListener('click', () => {
            currentDirectionIdx = idx;
            renderLineSchedule();
        });
        dirToggle.appendChild(btn);
    });

    lineScheduleList.innerHTML = '';
    const dayKey = getDayKey();
    const currentDir = currentLineData.directions[currentDirectionIdx];

    currentDir.stops.forEach(stop => {
        const item = document.createElement('div');
        item.className = 'schedule-item';
        const times = stop.schedule[dayKey] || [];
        
        item.innerHTML = `
            <div class="stop-listing">
                <span class="name">${stop.name}</span>
                <span class="times">${times.map(t => `<span class="time-pill">${t}</span>`).join('')}</span>
            </div>
            <button class="check-live-btn" onclick="selectStop({id: '${stop.id}', name: '${stop.name}'}, true)">LIVE</button>
        `;
        lineScheduleList.appendChild(item);
    });
}

function selectStop(stop, fromSchedule = false) {
    if (fromSchedule) {
        currentSystem = 'wieliczka';
    } else if (stop && stop.system) {
        currentSystem = stop.system;
    }

    hideAllViews();
    departuresBoard.style.display = 'block';
    searchInput.value = '';
    searchResults.style.display = 'none';
    
    if (!fromSchedule) currentHighlightLine = null;
    
    currentStop = stop;
    currentStopName.textContent = stop.name;
    currentStopId.textContent = `ID: ${stop.id}`;
    
    // Dynamicznie dostosuj opis firmy ładującej
    const loadingSig = loadingSkeleton.querySelector('.company-sig-small');
    if (loadingSig) loadingSig.textContent = currentSystem === 'wieliczka' ? 'Wielicka Spółka Transportowa' : 'MPK Kraków';
    
    fetchDepartures(stop.id);
    refreshInterval = setInterval(() => fetchDepartures(stop.id, true), 10000);
    startCountdown();
}

async function fetchDepartures(stopId, isBg = false) {
    if (!isBg) { departuresList.innerHTML = ''; loadingSkeleton.style.display = 'block'; }
    spinner.style.display = 'block';
    
    try {
        const url = currentSystem === 'krakow' ? `/api/mpk/departures/${stopId}` : `/api/departures/${stopId}`;
        const res = await fetch(url);
        const data = await res.json();
        renderDepartures(data.departures);
        secondsLeft = 10;
    } catch (err) { showError("Błąd połączenia z API."); }
    finally { loadingSkeleton.style.display = 'none'; spinner.style.display = 'none'; }
}

function getLineColor(line) {
    const l = line.toUpperCase();
    const wieliczkaLines = ['J1', 'R2', 'G4', 'B2', 'G3', 'Z1', 'W2', 'D2'];
    if (wieliczkaLines.includes(l)) return "#05f234";
    return "#3b82f6"; // MPK Kraków – niebieski
}


function renderVehicleAttrs(attrs) {
    if (!attrs || !attrs.length) return '';
    const tags = [];
    if (attrs.includes('ac')) tags.push('<span class="attr-badge">Klimatyzacja</span>');
    if (attrs.includes('card_payment')) tags.push('<span class="attr-badge">Karta</span>');
    if (attrs.includes('cash_payment')) tags.push('<span class="attr-badge">Gotówka</span>');
    return tags.join('');
}

function renderDepartures(deps) {
    departuresList.innerHTML = '';
    if (!deps || deps.length === 0) {
        departuresList.innerHTML = '<div class="empty-state-row">Brak odjazdów w najbliższym czasie.</div>';
        return;
    }

    deps.forEach(d => {
        const isAtStop = d.timeRaw.toLowerCase().includes('odjeżdża');
        const isHighlighted = currentHighlightLine && d.line.toLowerCase() === currentHighlightLine.toLowerCase();
        const isCanceled = d.canceled;
        const isEstimated = d.is_estimated;
        
        // Sprawdzamy czy linia ma u nas rozkład
        const knownLines = ['J1', 'R2', 'G4', 'B2'];
        const isKnown = knownLines.includes(d.line.toUpperCase());

        const vehicleIcon = null; // usunięto
        const attrHtml = renderVehicleAttrs(d.vehicle_attributes);

        const row = document.createElement('div');
        row.className = `departure-row ${isHighlighted ? 'highlight-row' : ''} ${isCanceled ? 'canceled-row' : ''}`;
        row.innerHTML = `
            <div class="col-line">
                <span class="line-badge small ${isKnown ? 'clickable-badge' : ''}" 
                      style="background: ${isCanceled ? '#ef4444' : getLineColor(d.line)}; color: #000;"
                      ${isKnown && !isCanceled ? `onclick="selectLine('${d.line}')"` : ''}>
                    ${d.line}
                </span>
            </div>
            <div class="col-dir">
                <span class="dir-name ${isCanceled ? 'dir-canceled' : ''}">${d.direction}</span>
                <span class="vehicle-attrs">${attrHtml}</span>
            </div>
            <div class="col-time-wrap">
                <div class="col-time ${isAtStop ? 'at-stop' : ''} ${isCanceled ? 'time-canceled' : ''}">${isCanceled ? 'ODWOŁANY' : d.timeRaw}</div>
                ${currentSystem === 'wieliczka' && !isEstimated && !isCanceled ? '<span class="no-gps-badge" title="Brak połączenia z pojazdem – czas rozkładowy">Brak GPS</span>' : ''}
            </div>
        `;
        departuresList.appendChild(row);
    });
}

// Nawigacja - Przyciski Wstecz
document.querySelectorAll('.back-btn').forEach(btn => {
    btn.addEventListener('click', () => {
        const isFromLiveToSchedule = (departuresBoard.style.display === 'block' && currentLineData);
        hideAllViews();
        if (isFromLiveToSchedule) {
            lineView.style.display = 'block';
        } else {
            welcomeState.style.display = 'block';
            currentLineData = null; // Resetujemy dane linii przy powrocie do dashboardu
        }
    });
});

function startCountdown() {
    secondsLeft = 10;
    if(countdownInterval) clearInterval(countdownInterval);
    countdownInterval = setInterval(() => {
        secondsLeft--;
        if(secondsLeft <= 0) secondsLeft = 10;
        countdownEl.textContent = `${secondsLeft}s`;
    }, 1000);
}

function showError(m) {
    errorBanner.textContent = m;
    errorBanner.style.display = 'block';
    setTimeout(() => errorBanner.style.display = 'none', 4000);
}

document.addEventListener('click', (e) => {
    if (!searchInput.contains(e.target) && !searchResults.contains(e.target)) {
        searchResults.style.display = 'none';
    }
});

fetchStops();
fetchKrakowStops();
