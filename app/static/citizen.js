const $ = (id) => document.getElementById(id);
const map = baseMap("map", 12);
let pin = null, pinSource = null, placed = null;

fetch("/api/geo/municipalities").then((r) => r.json()).then((g) =>
  L.geoJSON(g, { style: { color: "#5b6475", weight: 1, fillOpacity: 0.03 } }).addTo(map));

function setPin(latlng, source) {
  if (pin) pin.setLatLng(latlng); else pin = L.marker(latlng, { draggable: true }).addTo(map);
  pin.off("dragend").on("dragend", () => { pinSource = "pin"; showPin(); });
  pinSource = source; showPin();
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
        (to.length ? "до: " + to.join(", ") : "") + (merged ? " · споено со постоечка пријава" : ""), "ok");
    } else showBanner("Не е испратено", r.message || "Не разбравме што пријавувате. Опишете го попрецизно.", "warn");
    if (r.sensitive) $("emergency").hidden = false;
    if (r.lat && r.items.length) { placed && map.removeLayer(placed); placed = L.circleMarker([r.lat, r.lon], { radius: 9, color: "#b3261e" }).addTo(map).bindTooltip("Тука е заведено").openTooltip(); }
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
const LOC = { street: "улица од текстот", text: "од текстот", pin: "од пинот", browser: "од пинот", account: "од адресата на сметката" };
function showProfile(me) {
  $("profile").innerHTML = `Сметка: <b>${esc(me.name)}</b> · ${esc(me.address)}, ${esc(me.municipality)} · ${esc(me.phone)}`;
}
function renderResult(r) {
  if (!r.items.length) { $("result").innerHTML = `<div class="entry">${esc(r.message)}</div>`; return; }
  const byId = Object.fromEntries(lastItems.map((i) => [i.id, i]));
  const loc = LOC[r.location_source] || null;
  $("result").innerHTML = `<div class="muted" style="margin-bottom:6px">Разбравме ${r.items.length === 1 ? "едно нешто" : r.items.length + " работи"}
    ${loc && r.municipality ? ` · локација ${loc}: ${r.street ? esc(r.street) + ", " : ""}${esc(r.municipality_name || "")}` : ""} · <span class="chip">${esc(r.method)}</span></div>
    <div class="list">${r.items.map((x) => { const it = byId[x.item_id]; if (!it) return "";
      return `<div class="entry"><div class="head"><h3>${esc(it.title)}</h3><span class="pill ${it.status}">${esc(it.status_label)}</span></div>
      <div class="meta muted">→ ${esc(it.institution)}${it.municipality ? " · " + esc(it.municipality) : ""}</div>
      ${x.grouped_with_existing ? `<div class="meta muted">Споено со постоечка пријава (${it.incident.reports} граѓани го пријавиле истиот проблем)</div>` : ""}
      ${it.template_url ? `<div class="meta"><a href="${it.template_url}" target="_blank">Отвори образец и упатство →</a></div>` : ""}</div>`; }).join("")}</div>`;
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
loadAccounts();
setInterval(loadItems, 8000);
