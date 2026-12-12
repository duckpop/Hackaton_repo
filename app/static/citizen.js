const $ = (id) => document.getElementById(id);
const map = baseMap("map", 12);
let pin = null, pinSource = null;
const placed = L.layerGroup().addTo(map), preview = L.layerGroup().addTo(map);

fetch("/api/geo/municipalities").then((r) => r.json()).then((g) =>
  L.geoJSON(g, { style: { color: "#5b6475", weight: 1, fillOpacity: 0.03 } }).addTo(map));

function setPin(latlng, source) {
  if (pin) pin.setLatLng(latlng); else pin = L.marker(latlng, { draggable: true }).addTo(map);
  pin.off("dragend").on("dragend", () => { pinSource = "pin"; showPin(); });
  pinSource = source; showPin(); lastPreviewText = ""; schedulePreview();
}
function showPin() {
  const p = pin.getLatLng();
  $("pininfo").textContent = `Пин: ${p.lat.toFixed(4)}, ${p.lng.toFixed(4)}${pinSource === "browser" ? " (од уредот, може да се помести)" : ""}`;
}
map.on("click", (e) => setPin(e.latlng, "pin"));
$("hidden").onchange = (e) => { if (e.target.checked) $("emergency").hidden = false; };
$("clearpin").onclick = () => { if (pin) { map.removeLayer(pin); pin = null; } $("pininfo").textContent = "Кликнете на мапата за да означите каде е проблемот."; };
$("locate").onclick = () => {
  if (!navigator.geolocation) return ($("error").textContent = "Уредот не дава локација.");
  navigator.geolocation.getCurrentPosition(
    (p) => { const ll = [p.coords.latitude, p.coords.longitude]; setPin(ll, "browser"); map.setView(ll, 15); },
    () => ($("error").textContent = "Локацијата не е дозволена. Поставете пин рачно."),
    { enableHighAccuracy: true, timeout: 10000 });
};

async function loadAccounts() {
  const [acc, me] = await Promise.all([api("/api/demo/accounts"), api("/api/me")]);
  $("account").innerHTML = `<option value="">— изберете граѓанин —</option>` +
    acc.citizens.map((c) => `<option value="${c.id}">${esc(c.name)} · ${esc(c.municipality)}</option>`).join("");
  if (me.role === "citizen") { $("account").value = me.id; showProfile(me); }
  else if (acc.citizens.length) { showProfile(await api("/api/login", { method: "POST", body: JSON.stringify({ role: "citizen", id: acc.citizens[0].id }) })); $("account").value = acc.citizens[0].id; }
  loadItems();
}
$("account").onchange = async (e) => {
  if (!e.target.value) return;
  showProfile(await api("/api/login", { method: "POST", body: JSON.stringify({ role: "citizen", id: e.target.value }) }));
  $("result").innerHTML = ""; lastKey = null; lastItems = []; loadItems();
};

$("send").onclick = async () => {
  const text = $("text").value.trim();
  $("error").textContent = "";
  if (text.length < 3) return ($("error").textContent = "Напишете го проблемот или барањето.");
  $("send").disabled = true; $("send").textContent = "Се анализира…";
  try {
    const body = { text, hidden: $("hidden").checked };
    if (pin) { const p = pin.getLatLng(); Object.assign(body, { lat: p.lat, lon: p.lng, location_source: pinSource }); }
    const r = await api("/api/submit", { method: "POST", body: JSON.stringify(body) });
    const dups = r.duplicates || [];
    if (!r.items.length && dups.length) {  // everything in it was already reported from this account
      showBanner("Веќе пријавено · не е испратено повторно", dups.map((d) => d.title).join(", "), "warn");
      $("result").innerHTML = `<div class="entry">${esc(r.message)}</div>`;
      if (!r.hidden) { lastKey = null; await loadItems(); }
      return;
    }
    if (r.hidden) {
      $("text").value = ""; $("hidden").checked = false; $("emergency").hidden = !r.sensitive;
      $("result").innerHTML = `<div class="entry">Пријавата е испратена до надлежната институција. Не се чува во вашата листа и нема да добиете одговор.</div>`;
      showBanner("✓ Скриената пријава е испратена", "до надлежната институција. Не се чува во вашата листа.", "ok");
      setTimeout(() => { $("result").innerHTML = ""; }, 15000);
      return;
    }
    await loadItems();
    renderResult(r);
    if (r.items.length) {
      const byId = Object.fromEntries(lastItems.map((i) => [i.id, i]));
      const to = [...new Set(r.items.map((x) => byId[x.item_id] && byId[x.item_id].institution).filter(Boolean))];
      const merged = r.items.some((x) => x.grouped_with_existing);
      showBanner(r.items.length === 1 ? "✓ Пријавата е испратена" : `✓ Испратени се ${r.items.length} барања`,
        (to.length ? "до: " + to.join(", ") : "") + (merged ? " · споено со постоечка пријава" : "") +
        (dups.length ? ` · веќе пријавено, не е повторено: ${dups.map((d) => d.title).join(", ")}` : ""), "ok");
    } else showBanner("Не е испратено", r.message || "Не разбравме што пријавувате. Опишете го попрецизно.", "warn");
    if (r.sensitive) $("emergency").hidden = false;
    if (r.lat && r.items.length) { preview.clearLayers(); $("locinfo").textContent = ""; drawLocation(r, placed, true); }
    if (r.items.length) $("text").value = "";
  } catch (e) { $("error").textContent = e.message; showBanner("Не е испратено", e.message, "err"); }
  finally { $("send").disabled = false; $("send").textContent = "Испрати"; }
};

let lastItems = [], lastKey = null, bannerTimer = null;
function showBanner(title, detail, kind) {
  let b = $("banner");
  if (!b) { b = document.createElement("div"); b.id = "banner"; b.setAttribute("role", "status"); b.setAttribute("aria-live", "polite"); document.body.appendChild(b);
    b.onclick = () => b.classList.remove("show"); }
  b.className = "banner " + kind;
  b.innerHTML = `<b>${esc(title)}</b>${detail ? `<span>${esc(detail)}</span>` : ""}`;
  void b.offsetWidth; b.classList.add("show");
  clearTimeout(bannerTimer); bannerTimer = setTimeout(() => b.classList.remove("show"), kind === "ok" ? 7000 : 10000);
}
const LOC = { address: "адреса од текстот", street: "улица од текстот", text: "место од текстот", pin: "од пинот", browser: "од пинот", account: "од адресата на сметката" };
const streetLabel = (r) => r.street ? `${r.street}${r.house_number ? " " + r.house_number : ""}` : "";

// Draws where a message is located: the house as a pin, a street as its whole length, else a circle.
function drawLocation(r, layer, final) {
  layer.clearLayers();
  const color = final ? "#b3261e" : "#1f6feb";
  const label = (final ? "Тука е заведено: " : "Препознаено: ") +
    (streetLabel(r) || r.place || r.municipality_name || "") + (r.house_number && !r.exact ? " (најблиску)" : "");
  let bounds = null;
  if (r.street_lines || r.lines) {
    const lines = r.street_lines || r.lines;
    const pl = L.polyline(lines, { color, weight: r.house_number ? 4 : 7, opacity: r.house_number ? 0.45 : 0.75, dashArray: final ? null : "8 6" }).addTo(layer);
    bounds = pl.getBounds();
    if (!r.house_number) pl.bindTooltip(label, { sticky: true });
  }
  if (r.house_number) {
    L.marker([r.lat, r.lon], { title: label, opacity: final ? 1 : 0.8 }).addTo(layer).bindTooltip(label).openTooltip();
    map.setView([r.lat, r.lon], 17);
  } else if (bounds) {
    map.fitBounds(bounds, { padding: [30, 30], maxZoom: 17 });
    L.popup({ closeButton: false, autoClose: false, closeOnClick: false, className: "loc-pop" }).setLatLng([r.lat, r.lon]).setContent(esc(label)).addTo(layer);
  } else if (final) {
    L.circleMarker([r.lat, r.lon], { radius: 9, color }).addTo(layer).bindTooltip(label).openTooltip();
  } else {
    L.circle([r.lat, r.lon], { radius: 700, color, weight: 2, fillOpacity: 0.08, dashArray: "6 6" }).addTo(layer).bindTooltip(label);
    map.setView([r.lat, r.lon], 14);
  }
}

// Live preview while typing: offline street/address/place lookup, no model calls.
let previewTimer = null, previewSeq = 0, lastPreviewText = "";
function schedulePreview() {
  clearTimeout(previewTimer);
  previewTimer = setTimeout(runPreview, 600);
}
async function runPreview() {
  const text = $("text").value.trim(), seq = ++previewSeq;
  if (text.length < 4) { preview.clearLayers(); $("locinfo").textContent = ""; lastPreviewText = ""; return; }
  const body = { text };
  if (pin) { const p = pin.getLatLng(); Object.assign(body, { lat: p.lat, lon: p.lng }); }
  const key = JSON.stringify(body);
  if (key === lastPreviewText) return;
  lastPreviewText = key;
  let r;
  try { r = await api("/api/geo/locate", { method: "POST", body: JSON.stringify(body) }); }
  catch (e) { if (seq === previewSeq) $("locinfo").textContent = e.message; return; }
  if (seq !== previewSeq) return; // a newer keystroke already asked
  r.house_number = r.number;
  if (["address", "street", "text"].includes(r.source)) {
    placed.clearLayers();
    drawLocation(r, preview, false);
    const what = r.source === "address" ? `адреса ${streetLabel(r)}${r.exact ? "" : " (најблискиот познат број)"}`
      : r.source === "street" ? `улица ${r.street} (цела улица)` : r.place || r.municipality_name;
    $("locinfo").innerHTML = `📍 Препознаено во текстот: <b>${esc(what)}</b>, Општина ${esc(r.municipality_name)}`;
  } else {
    preview.clearLayers();
    $("locinfo").textContent = r.source === "account" ? "Во текстот нема улица или место: ќе се користи пинот или адресата од сметката." : "";
  }
}
$("text").addEventListener("input", schedulePreview);
function showProfile(me) {
  if (me.home) map.setView(me.home, 14);
  $("profile").innerHTML = `Сметка: <b>${esc(me.name)}</b> · ${esc(me.address)}, ${esc(me.municipality)} · ${esc(me.phone)}`;
}
function renderResult(r) {
  if (!r.items.length) { $("result").innerHTML = `<div class="entry">${esc(r.message)}</div>`; return; }
  const byId = Object.fromEntries(lastItems.map((i) => [i.id, i]));
  const loc = LOC[r.location_source] || null;
  $("result").innerHTML = `<div class="muted" style="margin-bottom:6px">Разбравме ${r.items.length === 1 ? "едно нешто" : r.items.length + " работи"}
    ${loc && r.municipality ? ` · локација ${loc}: ${r.street ? esc(streetLabel(r)) + ", " : r.place ? esc(r.place) + ", " : ""}Општина ${esc(r.municipality_name || "")}` : ""} · <span class="chip">${esc(r.method)}</span></div>
    <div class="list">${r.items.map((x) => { const it = byId[x.item_id]; if (!it) return "";
      return `<div class="entry"><div class="head"><h3>${esc(it.title)}</h3><span class="pill ${it.status}">${esc(it.status_label)}</span></div>
      <div class="meta muted">→ ${esc(it.institution)}${it.municipality ? " · " + esc(it.municipality) : ""}</div>
      ${x.grouped_with_existing ? `<div class="meta muted">Споено со постоечка пријава (${it.incident.reports} граѓани го пријавиле истиот проблем)</div>` : ""}
      ${it.template_url ? `<div class="meta"><a href="${it.template_url}" target="_blank">Отвори образец и упатство →</a></div>` : ""}</div>`; }).join("")}</div>
    ${(r.duplicates || []).map((d) => `<div class="entry muted">«${esc(d.title)}»: веќе го имате пријавено, не е испратено повторно.</div>`).join("")}`;
}

async function loadItems() {
  let fresh;
  try { fresh = await api("/api/my/items"); } catch (e) { return; }
  $("refreshed").textContent = "освежено " + new Date().toLocaleTimeString("mk-MK", { hour: "2-digit", minute: "2-digit" });
  const key = JSON.stringify(fresh);
  if (key === lastKey && lastItems.length) return; // nothing changed: do not redraw
  lastKey = key; lastItems = fresh;
  if (!lastItems.length) { $("items").innerHTML = `<div class="empty">Сè уште немате пријави или барања.</div>`; return; }
  const open = new Set([...document.querySelectorAll("#items textarea")].filter((t) => t.value).map((t) => t.dataset.id));
  if (open.size) return; // do not wipe a reply being typed
  $("items").innerHTML = lastItems.map((it) => `
    <div class="entry">
      <div class="head"><div><h3>${esc(it.title)}</h3>
        <div class="meta muted">${esc(it.institution)}${it.municipality ? " · " + esc(it.municipality) : ""} · ${when(it.created_at)}</div></div>
        <span class="pill ${it.status}">${esc(it.status_label)}</span></div>
      <p class="quote">${esc(it.text)}</p>
      ${it.incident && it.incident.reports > 1 ? `<div class="meta muted">Уште ${it.incident.reports - 1} граѓани го пријавија истиот проблем.</div>` : ""}
      ${it.template_url ? `<div class="meta"><a href="${it.template_url}" target="_blank">Отвори образец и упатство →</a></div>` : ""}
      ${timelineHtml(it.timeline)}
      ${it.status === "needs_info" ? `<div class="actions"><textarea data-id="${it.id}" placeholder="Вашиот одговор до институцијата"></textarea>
        <div class="row end"><button class="primary small" onclick="sendReply(${it.id})">Одговори</button></div></div>` : ""}
    </div>`).join("");
}
async function sendReply(id) {
  const ta = document.querySelector(`#items textarea[data-id="${id}"]`);
  if (!ta.value.trim()) return;
  try { await api(`/api/my/items/${id}/reply`, { method: "POST", body: JSON.stringify({ text: ta.value }) }); ta.value = ""; loadItems(); }
  catch (e) { alert(e.message); }
}
// ---- Voice input: record in the browser, transcribe with Whisper on the server ----
let rec = null, recChunks = [], recTimer = null, recStart = 0;
const MAX_REC_S = 90;
const MIC_ICONS = {
  idle: `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21M8.5 21h7"/></svg>`,
  rec: `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="7" y="7" width="10" height="10" rx="2.5" class="fill"/></svg>`,
  busy: `<svg viewBox="0 0 24 24" aria-hidden="true" class="spin"><path d="M12 3a9 9 0 1 0 9 9"/></svg>`,
};
let micLevel = null;  // animation frame that drives the sound-level ring while recording
function watchLevel(stream) {
  const ctx = new (window.AudioContext || window.webkitAudioContext)(), an = ctx.createAnalyser();
  ctx.createMediaStreamSource(stream).connect(an); an.fftSize = 512;
  const buf = new Uint8Array(an.fftSize);
  const tick = () => {
    an.getByteTimeDomainData(buf);
    let peak = 0; for (const v of buf) peak = Math.max(peak, Math.abs(v - 128));
    $("mic").style.setProperty("--level", Math.min(1, peak / 50).toFixed(2));
    micLevel = requestAnimationFrame(tick);
  };
  tick();
  return () => { cancelAnimationFrame(micLevel); ctx.close(); $("mic").style.setProperty("--level", 0); };
}
function micState(state, info) {
  const b = $("mic");
  b.classList.toggle("recording", state === "rec"); b.classList.toggle("busy", state === "busy");
  b.innerHTML = MIC_ICONS[state === "rec" ? "rec" : state === "busy" ? "busy" : "idle"];
  b.setAttribute("aria-label", state === "rec" ? "Запри снимање" : "Снимај глас");
  b.disabled = state === "busy";
  b.title = state === "rec" ? "Запри го снимањето" : "Зборувајте наместо да пишувате";
  $("micinfo").textContent = info || "";
}
async function startRec() {
  if (!navigator.mediaDevices || !window.MediaRecorder) return micState("idle", "Вашиот прелистувач не поддржува снимање глас.");
  let stream;
  try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); }
  catch (e) { return micState("idle", "Нема пристап до микрофонот. Дозволете го во прелистувачот."); }
  const type = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"].find((t) => MediaRecorder.isTypeSupported(t)) || "";
  rec = new MediaRecorder(stream, type ? { mimeType: type } : undefined);
  const stopLevel = watchLevel(stream);
  recChunks = [];
  rec.ondataavailable = (e) => e.data.size && recChunks.push(e.data);
  rec.onstop = async () => {
    stream.getTracks().forEach((t) => t.stop()); clearInterval(recTimer); stopLevel();
    const blob = new Blob(recChunks, { type: rec.mimeType || "audio/webm" }); rec = null;
    micState("busy", "Се препознава говорот…");
    try {
      const fd = new FormData(); fd.append("file", blob, "speech");
      const res = await fetch("/api/transcribe", { method: "POST", body: fd });
      const r = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(r.error || r.detail || "Говорот не може да се препознае.");
      if (!r.text) return micState("idle", "Не слушнавме ништо. Обидете се повторно.");
      const t = $("text"); t.value = (t.value.trim() ? t.value.trim() + " " : "") + r.text; t.focus();
      micState("idle", "Проверете го текстот и притиснете Испрати.");
    } catch (e) { micState("idle", e.message); }
  };
  rec.start(); recStart = Date.now();
  micState("rec", "Се снима… 0 s (притиснете повторно за крај)");
  recTimer = setInterval(() => {
    const s = Math.round((Date.now() - recStart) / 1000);
    if (s >= MAX_REC_S) return rec && rec.stop();
    $("micinfo").textContent = `Се снима… ${s} s (притиснете повторно за крај)`;
  }, 500);
}
$("mic").onclick = () => (rec ? rec.stop() : startRec());
micState("idle");

loadAccounts();
setInterval(loadItems, 8000);
