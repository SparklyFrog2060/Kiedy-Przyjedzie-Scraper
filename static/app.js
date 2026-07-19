const searchInput = document.getElementById('stopSearch');
const searchResults = document.getElementById('searchResults');
const spinner = document.getElementById('searchSpinner');
const errorBanner = document.getElementById('errorBanner');

const welcomeState = document.getElementById('welcomeState');
const departuresBoard = document.getElementById('departuresBoard');
const lineView = document.getElementById('lineView');
const searchContainer = document.querySelector('.search-container');

const currentStopName = document.getElementById('currentStopName');
const currentStopId = document.getElementById('currentStopId');
const departuresList = document.getElementById('departuresList');
const loadingSkeleton = document.getElementById('loadingSkeleton');
const countdownEl = document.getElementById('countdown');
const favoritesGrid = document.getElementById('favoritesGrid');
const favoritesEmpty = document.getElementById('favoritesEmpty');

const lineScheduleList = document.getElementById('lineScheduleList');
const dirToggle = document.getElementById('dirToggle');
const viewLineBadge = document.getElementById('viewLineBadge');
const viewLineName = document.getElementById('viewLineName');

const stopViewTabs = document.getElementById('stopViewTabs');
const livePanel = document.getElementById('livePanel');
const schedulePanel = document.getElementById('schedulePanel');
const scheduleList = document.getElementById('scheduleList');
const scheduleDayTabs = document.getElementById('scheduleDayTabs');
const bottomDock = document.getElementById('bottomDock');
const mapView = document.getElementById('mapView');

const SCHEDULE_SYSTEMS = ['wieliczka', 'mld'];

let unifiedStops = [];
let currentSystem = 'wieliczka';
let currentStop = null;
let currentScheduleDay = 'weekday';
let currentLineData = null;
let currentDirectionIdx = 0;
let currentHighlightLine = null;
let refreshInterval = null;
let favoritesRefreshInterval = null;
let countdownInterval = null;
let secondsLeft = 30;
let searchHiddenByLive = false;

const FAVORITES_KEY = 'wsiadamy_favorites';
const MAX_FAVORITES = 4;

function getDayKey() {
    const day = new Date().getDay();
    return (day === 0 || day === 6) ? 'sat' : 'mon-fri';
}

function loadFavorites() {
    try {
        const raw = window.localStorage.getItem(FAVORITES_KEY);
        return raw ? JSON.parse(raw) : [];
    } catch (err) {
        console.warn('Nie można odczytać ulubionych:', err);
        return [];
    }
}

function saveFavorites(favorites) {
    window.localStorage.setItem(FAVORITES_KEY, JSON.stringify(favorites));
}

function isFavorite(stop) {
    const favorites = loadFavorites();
    return favorites.some(f => f.id === stop.id && f.system === stop.system);
}

function addFavorite(stop) {
    const favorites = loadFavorites();
    if (isFavorite(stop)) {
        showError('Przystanek jest już w ulubionych.');
        return;
    }
    if (favorites.length >= MAX_FAVORITES) {
        showError('Możesz mieć maksymalnie 4 ulubione przystanki.');
        return;
    }
    favorites.push({ id: stop.id, name: stop.name, system: stop.system });
    saveFavorites(favorites);
    renderFavorites();
    showError('Dodano do ulubionych.');
}

function removeFavorite(stopId, system) {
    const favorites = loadFavorites().filter(f => !(f.id === stopId && f.system === system));
    saveFavorites(favorites);
    renderFavorites();
}

async function fetchFavoritePreview(stop, target) {
    target.textContent = 'Ładowanie...';
    try {
        const url = stop.system === 'krakow'
            ? `/api/mpk/departures/${stop.id}`
            : stop.system === 'mld'
                ? `/api/mld/departures/${encodeURIComponent(stop.id)}`
                : `/api/departures/${stop.id}`;
        const res = await fetch(url);
        if (!res.ok) throw new Error('Błąd API');
        const data = await res.json();
        const deps = (data.departures || []).slice(0, 3);
        if (!deps.length) {
            target.textContent = 'Brak najbliższych kursów';
            return;
        }
        target.innerHTML = deps.map(d => {
            const direction = d.direction ? ` ${d.direction}` : '';
            return `<span class="favorite-time-pill">${d.line}${direction} ${d.timeRaw}</span>`;
        }).join(' ');
    } catch (err) {
        target.textContent = 'Błąd pobierania kursów';
    }
}

function renderFavoriteTile(favorite) {
    const supportsSchedule = SCHEDULE_SYSTEMS.includes(favorite.system);
    const card = document.createElement('article');
    card.className = 'favorite-card';
    card.innerHTML = `
        <div class="favorite-card-header">
            <div>
                <h3>${favorite.name}</h3>
                <span class="favorite-badge">${favorite.system.toUpperCase()}</span>
            </div>
            <button type="button" class="favorite-remove-btn" title="Usuń z ulubionych">✕</button>
        </div>
        <div class="favorite-times">Ładowanie kursów...</div>
        <div class="favorite-actions">
            <button type="button" class="fav-btn live-btn">LIVE</button>
            ${supportsSchedule ? '<button type="button" class="fav-btn schedule-btn">Rozkład</button>' : ''}
        </div>
    `;

    const removeBtn = card.querySelector('.favorite-remove-btn');
    const timesEl = card.querySelector('.favorite-times');
    const liveBtn = card.querySelector('.live-btn');
    const scheduleBtn = card.querySelector('.schedule-btn');

    removeBtn.addEventListener('click', (evt) => {
        evt.stopPropagation();
        removeFavorite(favorite.id, favorite.system);
    });

    if (liveBtn) {
        liveBtn.addEventListener('click', (evt) => {
            evt.stopPropagation();
            selectStop({ id: favorite.id, name: favorite.name, system: favorite.system }, false, 'live');
        });
    }

    if (scheduleBtn) {
        scheduleBtn.addEventListener('click', (evt) => {
            evt.stopPropagation();
            selectStop({ id: favorite.id, name: favorite.name, system: favorite.system }, false, 'schedule');
        });
    }

    card.addEventListener('click', () => {
        selectStop({ id: favorite.id, name: favorite.name, system: favorite.system }, false, 'live');
    });

    card.dataset.stopId = favorite.id;
    card.dataset.system = favorite.system;

    fetchFavoritePreview(favorite, timesEl);
    return card;
}

function refreshFavoriteTiles() {
    const favorites = loadFavorites();
    if (!welcomeState || welcomeState.style.display !== 'block' || !favorites.length) return;

    favoritesGrid.querySelectorAll('.favorite-card').forEach(card => {
        const stopId = card.dataset.stopId;
        const system = card.dataset.system;
        const target = card.querySelector('.favorite-times');
        if (stopId && system && target) {
            fetchFavoritePreview({ id: stopId, system }, target);
        }
    });
}

function startFavoritesRefresh() {
    if (favoritesRefreshInterval) clearInterval(favoritesRefreshInterval);
    if (!welcomeState || welcomeState.style.display !== 'block') return;
    favoritesRefreshInterval = setInterval(refreshFavoriteTiles, 10000);
}

function stopFavoritesRefresh() {
    if (favoritesRefreshInterval) {
        clearInterval(favoritesRefreshInterval);
        favoritesRefreshInterval = null;
    }
}

function renderFavorites() {
    const favorites = loadFavorites();
    favoritesGrid.innerHTML = '';
    if (!favorites.length) {
        favoritesEmpty.style.display = 'block';
        stopFavoritesRefresh();
        return;
    }
    favoritesEmpty.style.display = 'none';
    favorites.forEach(fav => favoritesGrid.appendChild(renderFavoriteTile(fav)));
    startFavoritesRefresh();
}

async function fetchUnifiedStops() {
    try {
        const res = await fetch('/api/unified-stops');
        if (!res.ok) return;
        const data = await res.json();
        unifiedStops = data.stops || [];
    } catch (err) { console.error(err); }
}

searchInput.addEventListener('input', (e) => {
    const query = e.target.value.trim().toLowerCase();
    searchResults.innerHTML = '';
    if (query.length < 1) { collapseSearchResults(); return; }

    const wieliczkaResults = [];
    const groupsResults = [];

    // Wieliczka: suggested lines still at top
    if ("j1".includes(query)) wieliczkaResults.push({ type: 'line', system: 'wieliczka', name: 'Linia J1', id: 'J1', sub: 'Wieliczka - Janowice' });
    if ("r2".includes(query)) wieliczkaResults.push({ type: 'line', system: 'wieliczka', name: 'Linia R2', id: 'R2', sub: 'Wieliczka - Jankówka' });
    if ("g4".includes(query)) wieliczkaResults.push({ type: 'line', system: 'wieliczka', name: 'Linia G4', id: 'G4', sub: 'Wieliczka - Brzegi' });
    if ("b2".includes(query)) wieliczkaResults.push({ type: 'line', system: 'wieliczka', name: 'Linia B2', id: 'B2', sub: 'Wieliczka - Grabie - Brzegi' });

    // Find groups by name in unifiedStops
    const matches = unifiedStops
        .filter(s => s.name.toLowerCase().includes(query))
        .slice(0, 30);

    matches.forEach(g => groupsResults.push(g));

    // Render top suggested lines (small) if any
    if (typeof wieliczkaResults !== 'undefined' && wieliczkaResults.length) {
        const heading = document.createElement('li');
        heading.className = 'res-section-heading';
        heading.textContent = 'Proponowane linie';
        searchResults.appendChild(heading);
        wieliczkaResults.forEach(res => {
            const li = document.createElement('li');
            li.className = 'res-line';
            li.innerHTML = `
                <div class="res-type-badge badge-line">LINIA</div>
                <div class="res-info"><span class="res-name">${res.name}</span><span class="res-sub">${res.sub}</span></div>
            `;
            li.addEventListener('click', () => selectLine(res.id));
            searchResults.appendChild(li);
        });
    }

    // Render matched groups (stops)
    if (groupsResults.length) {
        const heading = document.createElement('li');
        heading.className = 'res-section-heading';
        heading.textContent = 'Przystanki';
        searchResults.appendChild(heading);

        groupsResults.forEach(group => {
            const li = document.createElement('li');
            li.className = 'stop-group';

            const header = document.createElement('div');
            header.className = 'stop-group-header';
            header.innerHTML = `
                <div class="res-info">
                    <span class="res-name">${group.name}</span>
                    <span class="res-sub">${group.variants.map(v => v.carrier).filter((v,i,a)=>a.indexOf(v)===i).join(' · ')}</span>
                </div>
                <div class="expander">▾</div>
            `;

            const variantsContainer = document.createElement('div');
            variantsContainer.className = 'stop-variants';
            variantsContainer.style.display = 'none';

            header.addEventListener('click', async () => {
                const isOpen = variantsContainer.style.display === 'block';
                variantsContainer.style.display = isOpen ? 'none' : 'block';
                header.querySelector('.expander').textContent = isOpen ? '▾' : '▴';
                if (!isOpen && variantsContainer.children.length === 0) {
                    // Populate variants lazily
                    for (const v of group.variants) {
                        const row = document.createElement('div');
                        row.className = 'stop-variant-row';
                        row.innerHTML = `
                            <div class="variant-meta"><strong>${v.carrier}</strong> ${v.label ? '('+v.label+')' : ''}</div>
                            <div class="variant-lines">Ładowanie...</div>
                            <div class="variant-actions">
                                <button type="button" class="fav-btn">♡</button>
                                <button type="button" class="check-live-btn">LIVE</button>
                            </div>
                        `;
                        const favBtn = row.querySelector('.fav-btn');
                        favBtn.addEventListener('click', (evt) => {
                            evt.stopPropagation();
                            addFavorite({ id: v.id, name: group.name, system: v.system });
                        });
                        const liveBtn = row.querySelector('.check-live-btn');
                        liveBtn.addEventListener('click', (evt) => {
                            evt.stopPropagation();
                            selectStop({ id: v.id, name: group.name, system: v.system }, false);
                        });
                        variantsContainer.appendChild(row);

                        // Fetch stop-lines lazily
                        fetchStopLines(v.system, v.id).then(info => {
                            const linesEl = row.querySelector('.variant-lines');
                            if (!info.cached) {
                                linesEl.textContent = 'Brak danych (otwórz przystanek aby załadować)';
                                return;
                            }
                            linesEl.innerHTML = '';
                            info.lines.forEach(l => {
                                const pill = document.createElement('span');
                                pill.className = 'line-pill-small';
                                const dirs = (l.directions || []).join(' | ');
                                pill.textContent = `${l.line} → ${dirs}`;
                                if (v.system === 'wieliczka') {
                                    pill.style.cursor = 'pointer';
                                    pill.addEventListener('click', () => selectLine(l.line));
                                }
                                linesEl.appendChild(pill);
                            });
                        }).catch(() => {
                            const linesEl = row.querySelector('.variant-lines');
                            linesEl.textContent = 'Błąd ładowania linii';
                        });
                    }
                }
            });

            li.appendChild(header);
            li.appendChild(variantsContainer);
            searchResults.appendChild(li);
        });
    }

    if ((wieliczkaResults.length + groupsResults.length) > 0) {
        // Ensure visible then expand (remove collapsed)
        searchResults.style.display = 'block';
        expandSearchResults();
    } else {
        collapseSearchResults();
    }
});

function collapseSearchResults() {
    searchResults.classList.add('collapsed');
}

function expandSearchResults() {
    searchResults.classList.remove('collapsed');
}

function setDockView(tab) {
    if (!bottomDock) return;
    bottomDock.querySelectorAll('.dock-btn').forEach(btn => {
        btn.classList.toggle('active', btn.dataset.dock === tab);
    });

    if (tab === 'mapa') {
        hideAllViews();
        if (mapView) mapView.style.display = 'block';
        return;
    }

    if (mapView) mapView.style.display = 'none';
    if (currentLineData) {
        hideAllViews();
        lineView.style.display = 'block';
        return;
    }
    if (currentStop) {
        hideAllViews();
        departuresBoard.style.display = 'block';
        return;
    }
    hideAllViews();
    welcomeState.style.display = 'block';
}

async function fetchStopLines(system, stopId) {
    const res = await fetch(`/api/stop-lines/${system}/${encodeURIComponent(stopId)}`);
    if (!res.ok) throw new Error('Stop lines fetch failed');
    return await res.json();
}


function hideAllViews() {
    welcomeState.style.display = 'none';
    departuresBoard.style.display = 'none';
    lineView.style.display = 'none';
    if(refreshInterval) clearInterval(refreshInterval);
    if(countdownInterval) clearInterval(countdownInterval);
    stopFavoritesRefresh();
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

function selectStop(stop, fromSchedule = false, targetTab = 'live') {
    if (fromSchedule) {
        currentSystem = 'wieliczka';
    } else if (stop && stop.system) {
        currentSystem = stop.system;
    }

    hideAllViews();
    departuresBoard.style.display = 'block';
    // Hide the search panel when opening LIVE from any flow.
    if (searchContainer) {
        searchContainer.style.display = 'none';
        searchHiddenByLive = true;
    }
    if (fromSchedule) {
        searchInput.value = '';
        searchResults.style.display = 'none';
    } else {
        collapseSearchResults();
        searchResults.style.display = 'none';
    }
    
    if (!fromSchedule) currentHighlightLine = null;
    
    currentStop = stop;
    currentStopName.textContent = stop.name;
    currentStopId.textContent = `ID: ${stop.id}`;
    
    // Dynamicznie dostosuj opis firmy ładującej
    const loadingSig = loadingSkeleton.querySelector('.company-sig-small');
    if (loadingSig) {
        if (currentSystem === 'wieliczka') {
            loadingSig.textContent = 'Wielicka Spółka Transportowa';
        } else if (currentSystem === 'krakow') {
            loadingSig.textContent = 'MPK Kraków';
        } else if (currentSystem === 'mld') {
            loadingSig.textContent = 'Małopolskie Dowozowe';
        }
    }

    updateStopViewTabs();
    setActiveStopTab(targetTab);
    if (targetTab === 'live') {
        fetchDepartures(stop.id);
        refreshInterval = setInterval(() => fetchDepartures(stop.id, true), 10000);
    }
    startCountdown();
}

function updateStopViewTabs() {
    if (!stopViewTabs) return;
    const supportsSchedule = SCHEDULE_SYSTEMS.includes(currentSystem);
    stopViewTabs.style.display = supportsSchedule ? 'flex' : 'none';
    if (!supportsSchedule) {
        if (schedulePanel) schedulePanel.style.display = 'none';
        if (livePanel) livePanel.style.display = 'block';
    }
}

function setActiveStopTab(tab) {
    if (!stopViewTabs) return;
    stopViewTabs.querySelectorAll('.tab-btn').forEach(btn => {
        btn.classList.toggle('active', btn.dataset.tab === tab);
    });
    if (tab === 'schedule') {
        if (livePanel) livePanel.style.display = 'none';
        if (schedulePanel) schedulePanel.style.display = 'block';
        loadStopSchedule();
    } else {
        if (schedulePanel) schedulePanel.style.display = 'none';
        if (livePanel) livePanel.style.display = 'block';
    }
}

async function loadStopSchedule() {
    if (!currentStop) return;
    if (!scheduleList) return;
    scheduleList.innerHTML = '<div class="empty-state-row">Ładowanie rozkładu...</div>';
    try {
        const url = `/api/schedule/${currentSystem}/${encodeURIComponent(currentStop.id)}?day=${encodeURIComponent(currentScheduleDay)}`;
        const res = await fetch(url);
        if (!res.ok) throw new Error('Błąd pobierania rozkładu');
        const data = await res.json();
        renderStopSchedule(data);
    } catch (err) {
        scheduleList.innerHTML = `<div class="empty-state-row">Błąd pobierania rozkładu.</div>`;
    }
}

function setScheduleDayButtonVisibility(showSaturday, showSunday) {
    if (!scheduleDayTabs) return;
    const saturdayBtn = scheduleDayTabs.querySelector('[data-day="saturday"]');
    const sundayBtn = scheduleDayTabs.querySelector('[data-day="sunday"]');

    if (saturdayBtn) {
        saturdayBtn.style.display = showSaturday ? 'inline-flex' : 'none';
    }
    if (sundayBtn) {
        sundayBtn.style.display = showSunday ? 'inline-flex' : 'none';
    }

    if (!showSunday && currentScheduleDay === 'sunday') {
        currentScheduleDay = 'weekday';
    }
    if (!showSaturday && currentScheduleDay === 'saturday') {
        currentScheduleDay = 'weekday';
    }

    scheduleDayTabs.querySelectorAll('.schedule-day-btn').forEach(b => {
        b.classList.toggle('active', b.dataset.day === currentScheduleDay);
    });
}

function updateScheduleDayTabsForWieliczka(departures) {
    if (!scheduleDayTabs) return;
    const lines = departures.map(dep => (dep.line || '').toUpperCase().trim()).filter(Boolean);
    const hasSpecialSunday = lines.some(line => ['J1', 'Z1'].includes(line));
    const hasSaturdayAllowed = lines.some(line => !['L1', 'P1'].includes(line));
    setScheduleDayButtonVisibility(hasSaturdayAllowed, hasSpecialSunday);
}

function renderStopSchedule(data) {
    scheduleList.innerHTML = '';
    const departures = data.departures || [];
    const scheduleHeaderNote = document.querySelector('.schedule-header p');
    if (scheduleHeaderNote) {
        scheduleHeaderNote.textContent = data.day_label
            ? `Wybrano: ${data.day_label}`
            : 'Wybierz dzień tygodnia i sprawdź rozkład.';
    }

    if (currentSystem === 'wieliczka') {
        updateScheduleDayTabsForWieliczka(departures);
    } else {
        setScheduleDayButtonVisibility(true, true);
    }

    if (!departures.length) {
        scheduleList.innerHTML = '<div class="empty-state-row">Brak rozkładu dla tego przystanku.</div>';
        return;
    }

    departures.forEach(dep => {
        const item = document.createElement('div');
        item.className = 'schedule-group';
        const times = dep.times || [];
        let timesHtml = '';

        if (dep.pdf_url) {
            timesHtml = `<a class="time-pill pdf-link" href="${dep.pdf_url}" target="_blank" rel="noopener">${dep.pdf_name || 'Otwórz rozkład PDF'}</a>`;
        } else if (times.length) {
            timesHtml = times.map(time => `<span class="time-pill">${time}</span>`).join('');
        } else {
            timesHtml = '<span class="time-pill">Brak godzin</span>';
        }

        item.innerHTML = `
            <div class="schedule-group-header">
                <span class="line-name">${dep.line || '??'}</span>
                <span class="line-direction">${dep.direction || ''}</span>
            </div>
            <div class="schedule-times">${timesHtml}</div>
        `;
        scheduleList.appendChild(item);
    });
}

if (stopViewTabs) {
    stopViewTabs.addEventListener('click', (e) => {
        const btn = e.target.closest('.tab-btn');
        if (!btn) return;
        const tab = btn.dataset.tab;
        if (!tab) return;
        setActiveStopTab(tab);
    });
}

if (bottomDock) {
    bottomDock.addEventListener('click', (e) => {
        const btn = e.target.closest('.dock-btn');
        if (!btn) return;
        const tab = btn.dataset.dock;
        if (!tab) return;
        setDockView(tab);
    });
}

if (scheduleDayTabs) {
    scheduleDayTabs.addEventListener('click', (e) => {
        const btn = e.target.closest('.schedule-day-btn');
        if (!btn) return;
        const day = btn.dataset.day;
        if (!day || day === currentScheduleDay) return;
        currentScheduleDay = day;
        scheduleDayTabs.querySelectorAll('.schedule-day-btn').forEach(b => b.classList.toggle('active', b.dataset.day === day));
        if (schedulePanel && schedulePanel.style.display === 'block') {
            loadStopSchedule();
        }
    });
}

async function fetchDepartures(stopId, isBg = false) {
    if (!isBg) { departuresList.innerHTML = ''; loadingSkeleton.style.display = 'block'; }
    spinner.style.display = 'block';
    
    try {
        const url = currentSystem === 'krakow'
            ? `/api/mpk/departures/${stopId}`
            : currentSystem === 'mld'
                ? `/api/mld/departures/${encodeURIComponent(stopId)}`
                : `/api/departures/${stopId}`;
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
    if (currentSystem === 'mld') return "#facc15"; // Małopolskie Dowozowe – żółty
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
                if (searchHiddenByLive && searchContainer) {
                    searchContainer.style.display = 'block';
                    searchHiddenByLive = false;
                }
                // If there is a search query, restore and repopulate results (uncollapse)
                if (searchInput.value && searchInput.value.trim().length > 0) {
                    expandSearchResults();
                    // re-trigger input handling to rebuild list
                    searchInput.dispatchEvent(new Event('input'));
                } else {
                    collapseSearchResults();
                }
                startFavoritesRefresh();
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
        collapseSearchResults();
    }
});

fetchUnifiedStops();
renderFavorites();
