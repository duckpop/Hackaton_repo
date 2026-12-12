const $ = (id) => document.getElementById(id);
const map = baseMap("map", 12);
const markers = L.layerGroup().addTo(map);
let geo = null, area = null, me = null, tab = "issues", openId = null, incidents = [], requests = [];
const showAll = new Set();
let lastKey = null;
let munFilter = "";  // "" = all municipalities; only for institutions covering more than one
const COLORS = { critical: "#b3261e", high: "#d1491f", medium: "#c98a00", low: "#6b7280" };
const SCOPE = {
  water: "Ги гледате проблемите со вода во вашето подрачје (означено на мапата) и барањата испратени до вас.",
  electricity: "Ги гледате проблемите со струја низ цела Македонија и барањата испратени до вас.",
  municipality: "Ги гледате комуналните проблеми во вашата општина и проблемите со вода (само преглед), како и барањата испратени до вас. Струјата (ЕВН) не е под општината.",
  mvr: "Ги гледате пријавите за семејно насилство (секогаш итни, видливи само за МВР). Барањата за документи се одговараат веднаш со образец.",
};

async function init() {
  const [acc, who, g] = await Promise.all([api("/api/demo/accounts"), api("/api/me"), api("/api/geo/municipalities")]);
  geo = g;
  const GROUPS = [["national", "Национални"], ["skopje", "Град Скопје"], ["municipality", "Општини"], ["water", "Јавни комунални претпријатија (вода)"]];
  $("account").innerHTML = `<option value="">— изберете институција —</option>` + GROUPS.map(([g, label]) =>
    `<optgroup label="${label}">${acc.institutions.filter((i) => i.group === g)
      .sort((a, b) => g === "skopje" ? (a.kind === "water" ? -1 : b.kind === "water" ? 1 : a.name.localeCompare(b.name, "mk")) : a.name.localeCompare(b.name, "mk"))
      .map((i) => `<option value="${i.id}">${esc(i.name)}</option>`).join("")}</optgroup>`).join("");
  if (who.role === "institution") { me = who; $("account").value = who.id; }
  else { const first = acc.institutions[0]; me = await api("/api/login", { method: "POST", body: JSON.stringify({ role: "institution", id: first.id }) }); $("account").value = first.id; }
  onAccount();
}
$("account").onchange = async (e) => {
  if (!e.target.value) return;
  me = await api("/api/login", { method: "POST", body: JSON.stringify({ role: "institution", id: e.target.value }) });
  openId = null; lastKey = null; munFilter = ""; onAccount();
};
function onAccount() {
  $("scope").textContent = SCOPE[me.kind] || "";
  if (area) map.removeLayer(area);
  const own = me.municipalities ? new Set(me.municipalities) : null;
  const feats = own ? geo.features.filter((f) => own.has(f.properties.id)) : geo.features;
  area = L.geoJSON({ type: "FeatureCollection", features: feats }, { style: { color: "#6b7486", weight: own ? 2 : 1, fillOpacity: 0.04 } }).addTo(map);
  map.fitBounds(area.getBounds(), { padding: [10, 10] });
  load();
}
$("tab-issues").onclick = () => { tab = "issues"; openId = null; render(); };
$("tab-requests").onclick = () => { tab = "requests"; openId = null; render(); };

async function load() {
  let fresh;
  try { fresh = await Promise.all([api("/api/inst/incidents"), api("/api/inst/requests")]); }
  catch (e) { return; }
  const key = JSON.stringify(fresh);
  $("refreshed").textContent = "освежено " + clock();
  if (key === lastKey) return; // nothing changed: keep the page as the user left it
  lastKey = key;
  [incidents, requests] = fresh;
  const activeIssues = incidents.filter((i) => i.can_act && i.status !== "resolved").length;
  const openReq = requests.filter((r) => ["sent", "in_review"].includes(r.status)).length;
  $("n-issues").textContent = activeIssues ? `(${activeIssues})` : "";
  $("n-requests").textContent = openReq ? `(${openReq})` : "";
  drawMarkers();
  if (!document.activeElement || !["TEXTAREA", "INPUT"].includes(document.activeElement.tagName)) render();
}

const multiMun = () => me && (!me.municipalities || me.municipalities.length > 1);
const inMun = (x) => !munFilter || x.municipality === munFilter;
function drawMarkers() {
  markers.clearLayers();
  incidents.filter(inMun).forEach((i) => {
    const resolved = i.status === "resolved", c = resolved ? "#1e7a4c" : COLORS[i.priority.level];
    L.circleMarker([i.lat, i.lon], { radius: 7 + Math.min(i.priority.reports, 6) * 1.5, color: c, weight: 2,
      fillColor: i.can_act ? c : "#fff", fillOpacity: i.can_act ? 0.75 : 0.9 })
      .bindTooltip(`${esc(i.title)} · ${esc(i.priority.label)}`).on("click", () => { tab = "issues"; openId = i.id; jumpToOpen = true; render(); scrollToOpen(); })
      .addTo(markers);
  });
}
let jumpToOpen = false; // a map click opens the case on whichever page holds it
const scrollToOpen = () => setTimeout(() => document.querySelector(".entry.open")?.scrollIntoView({ behavior: "smooth", block: "center" }), 30);

// Sorting and filtering, remembered per browser.
const SORTS = {
  issues: [["priority", "Највисок приоритет"], ["oldest", "Најстари прво"], ["newest", "Најнови прво"]],
  requests: [["oldest", "Најстари прво"], ["newest", "Најнови прво"]],
};
const view = JSON.parse(localStorage.getItem("inst-view") || "{}");
view.issues ||= "priority"; view.requests ||= "oldest"; view.show ||= "open";
const saveView = () => localStorage.setItem("inst-view", JSON.stringify(view));
const time = (iso) => new Date(iso).getTime();
const isClosed = (x) => ["resolved", "done", "rejected", "instant"].includes(x.status);
function sortTools() {
  const t = me && me.kind === "mvr" && tab === "requests" ? null : tab;
  document.querySelector(".toolbar").hidden = !t;
  if (!t) return;
  $("sort").innerHTML = SORTS[t].map(([v, l]) => `<option value="${v}">${l}</option>`).join("");
  $("sort").value = view[t]; $("show").value = view.show;
}
$("sort").onchange = (e) => { view[tab] = e.target.value; saveView(); pageReset(tab); render(); };
$("show").onchange = (e) => { view.show = e.target.value; saveView(); pageReset("issues"); pageReset("requests"); render(); };
// Municipality filter: the municipalities that have cases in this tab (with the status filter applied), with counts.
function munTools(list) {
  $("munwrap").hidden = !multiMun();
  if (!multiMun()) return;
  const counts = {};
  list.forEach((x) => { if (x.municipality) counts[x.municipality] = (counts[x.municipality] || 0) + 1; });
  if (munFilter && !counts[munFilter]) counts[munFilter] = 0;
  const names = Object.keys(counts).sort((a, b) => a.localeCompare(b, "mk"));
  $("mun").innerHTML = `<option value="">Сите општини (${list.length})</option>` +
    names.map((n) => `<option value="${esc(n)}">${esc(n)} (${counts[n]})</option>`).join("");
  $("mun").value = munFilter;
}
$("mun").onchange = (e) => {
  munFilter = e.target.value; pageReset("issues"); pageReset("requests"); openId = null;
  drawMarkers(); render();
  const f = munFilter && geo.features.find((x) => x.properties.name === munFilter);
  map.fitBounds(f ? L.geoJSON(f).getBounds() : area.getBounds(), { padding: [10, 10] });
};
function arrange(list, kind) {
  const byStatus = list.filter((x) => view.show === "all" || (view.show === "open" ? !isClosed(x) : isClosed(x)));
  munTools(byStatus);
  const shown = byStatus.filter(inMun);
  const by = view[kind];
  const key = kind === "issues" && by === "priority"
    ? (a, b) => b.priority.score - a.priority.score || time(a.created_at) - time(b.created_at)  // ties: waiting longest first
    : by === "oldest" ? (a, b) => time(a.created_at) - time(b.created_at) : (a, b) => time(b.created_at) - time(a.created_at);
  // The institution's own cases first; view-only ones (e.g. water for a municipality) after them.
  shown.sort((a, b) => (kind === "issues" ? (b.can_act - a.can_act) : 0) || key(a, b));
  $("shown").textContent = `${shown.length} од ${list.length}`;
  return shown;
}

function render() {
  sortTools();
  $("munwrap").hidden = true;  // shown again by arrange() when there is a list to filter
  $("tab-issues").classList.toggle("active", tab === "issues");
  $("tab-requests").classList.toggle("active", tab === "requests");
  if (me.kind === "mvr" && tab === "requests") return renderMvr();
  $("panel").innerHTML = tab === "issues" ? renderIssues() : renderRequests();
}

function renderIssues() {
  if (!incidents.length) return `<div class="empty">Нема пријавени проблеми.</div>`;
  const list = arrange(incidents, "issues");
  if (!list.length) return `<div class="empty">Нема проблеми за овој приказ.</div>`;
  if (jumpToOpen) { jumpToOpen = false; pageTo("issues", list.findIndex((i) => i.id === openId)); }
  const pg = paged("issues", list, render);
  return `<div data-pager="issues"></div>` + pg.items.map((i) => {
    const open = openId === i.id, resolved = i.status === "resolved";
    return `<div class="entry clickable ${open ? "open" : ""} ${i.can_act ? "" : "viewonly"}" onclick="toggle(event, ${i.id})">
      <div class="head"><div><h3>${esc(i.title)}</h3>
        <div class="meta muted">${esc(i.type)} · ${esc(i.municipality)} · ${i.priority.reports} ${i.priority.reports === 1 ? "граѓанин" : "граѓани"} · прва пријава ${when(i.created_at)}${i.priority.reports > 1 ? ` · последна ${when(i.last_report_at)}` : ""}</div></div>
        <div class="row">${resolved ? "" : `<span class="prio ${i.priority.level}" title="${esc(i.priority.why)}">${esc(i.priority.label)} · ×${i.priority.reports}</span>`}<span class="pill ${i.status}">${esc(i.status_label)}</span>${resolved && i.can_act ? trashButton(`/api/inst/incidents/${i.id}`, i.title) : ""}</div></div>
      ${i.can_act ? "" : `<div class="meta"><span class="chip">Само преглед · надлежно: ${esc(i.responsible)}</span></div>`}
      ${i.reports.some((r) => r.hidden) ? `<div class="meta"><span class="chip">🔒 ${i.reports.every((r) => r.hidden) ? "Скриена пријава" : "Вклучува скриени пријави"} · граѓанинот не очекува одговор, не го контактирајте преку апликацијата</span></div>` : ""}
      ${open ? `<div class="meta muted">${esc(i.priority.why)}</div>
        ${(showAll.has(i.id) ? i.reports : i.reports.slice(0, 1)).map((r) => `<p class="quote">${esc(r.text)}<br><span class="muted">${r.hidden ? "🔒 " : ""}${esc(r.by)}${r.phone ? " · " + esc(r.phone) : ""} · ${when(r.at)}</span></p>`).join("")}
        ${i.reports.length > 1 ? `<button class="small" style="margin-top:6px" onclick="event.stopPropagation(); toggleReports(${i.id})">${showAll.has(i.id) ? "Скриј ги другите пријави" : `+ уште ${i.reports.length - 1} пријави за истиот проблем`}</button>` : ""}
        ${timelineHtml(i.timeline)}
        ${i.can_act ? `<div class="actions" onclick="event.stopPropagation()">
          <textarea id="msg-${i.id}" placeholder="Порака до сите граѓани што го пријавиле (по избор)"></textarea>
          <div class="row end">
            ${i.status !== "in_progress" ? `<button class="small" onclick="setIssue(${i.id}, 'in_progress')">Во тек</button>` : ""}
            ${i.status !== "resolved" ? `<button class="small primary" onclick="setIssue(${i.id}, 'resolved')">Означи како решено</button>` : `<button class="small" onclick="setIssue(${i.id}, 'received')">Отвори повторно</button>`}
          </div></div>` : ""}` : ""}
    </div>`;
  }).join("") + pg.html;
}

function renderRequests() {
  if (!requests.length) return `<div class="empty">Нема барања за документи.</div>`;
  const list = arrange(requests, "requests");
  if (!list.length) return `<div class="empty">Нема барања за овој приказ.</div>`;
  const pg = paged("requests", list, render);
  return `<div data-pager="requests"></div>` + pg.items.map((r) => {
    const open = openId === "r" + r.id, closed = ["done", "rejected"].includes(r.status);
    return `<div class="entry clickable ${open ? "open" : ""}" onclick="toggle(event, 'r${r.id}')">
      <div class="head"><div><h3>${esc(r.title)}</h3>
        <div class="meta muted">${esc(r.citizen)} · ${esc(r.citizen_address)}, ${esc(r.citizen_municipality)} · ${esc(r.citizen_phone)} · ${when(r.created_at)}</div></div>
        <div class="row"><span class="pill ${r.status}">${esc(r.status_label)}</span>${closed ? trashButton(`/api/inst/requests/${r.id}`, r.title) : ""}</div></div>
      ${open ? `<p class="quote">${esc(r.text)}</p>${timelineHtml(r.timeline)}
        ${closed ? "" : `<div class="actions" onclick="event.stopPropagation()">
          <textarea id="rmsg-${r.id}" placeholder="Порака до граѓанинот"></textarea>
          <div class="row"><input type="file" id="rfile-${r.id}"></div>
          <div class="row end">
            ${r.status === "sent" ? `<button class="small" onclick="setReq(${r.id}, 'in_review')">Во обработка</button>` : ""}
            <button class="small" onclick="setReq(${r.id}, 'needs_info')">Побарај информации</button>
            <button class="small" onclick="setReq(${r.id}, 'rejected')">Одбиј</button>
            <button class="small primary" onclick="setReq(${r.id}, 'done')">Прикачи и заврши</button>
          </div></div>`}` : ""}
    </div>`;
  }).join("") + pg.html;
}

async function renderMvr() {
  const cat = await api("/api/catalogue");
  $("panel").innerHTML = `<div class="entry">Барањата до МВР се одговараат веднаш со образец и упатство, без чекање во сандаче.</div>` +
    cat.filter((c) => c.category === "МВР").map((c) => `<div class="entry"><div class="head"><h3>${esc(c.title)}</h3>
      <a href="/api/templates/${c.id}" target="_blank">Отвори образец →</a></div></div>`).join("");
}

function afterDelete() { lastKey = null; openId = null; load(); }
function toggleReports(id) { showAll.has(id) ? showAll.delete(id) : showAll.add(id); render(); }
function toggle(ev, id) {
  if (ev.target.closest("a, button, textarea, input")) return;
  openId = openId === id ? null : id; render();
  if (openId !== null && typeof id === "number") { const i = incidents.find((x) => x.id === id); if (i) map.setView([i.lat, i.lon], Math.max(map.getZoom(), 14)); }
}
async function setIssue(id, status) {
  lastKey = null;
  try { await api(`/api/inst/incidents/${id}/status`, { method: "POST", body: JSON.stringify({ status, text: $(`msg-${id}`)?.value || null }) }); await load(); render(); }
  catch (e) { alert(e.message); }
}
async function setReq(id, status) {
  lastKey = null;
  const fd = new FormData();
  fd.append("status", status); fd.append("text", $(`rmsg-${id}`).value);
  const f = $(`rfile-${id}`).files[0]; if (f) fd.append("file", f);
  try { await api(`/api/inst/requests/${id}/status`, { method: "POST", body: fd }); await load(); render(); }
  catch (e) { alert(e.message); }
}
init();
setInterval(load, 8000);
