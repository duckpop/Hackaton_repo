// Shared helpers for both windows.
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
// All times in Macedonian time (Europe/Skopje), 24-hour clock, whatever the device's own settings.
const TZ = "Europe/Skopje";
const _day = new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" });
const _clock = new Intl.DateTimeFormat("en-GB", { timeZone: TZ, hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const clock = (d = new Date()) => _clock.format(new Date(d));
const fullTime = (iso) => `${_day.format(new Date(iso)).split("-").reverse().join(".")} ${clock(iso)}`;  // 30.11.2026 22:15
const when = (iso) => {
  const d = new Date(iso), mins = Math.round((Date.now() - d) / 60000);
  if (mins < 1) return "сега";
  if (mins < 60) return `пред ${mins} мин`;
  const day = _day.format(d), today = _day.format(new Date()), yesterday = _day.format(new Date(Date.now() - 864e5));
  if (day === today) return `денес во ${clock(d)}`;
  if (day === yesterday) return `вчера во ${clock(d)}`;
  return fullTime(d);
};
async function api(path, opts = {}) {
  const res = await fetch(path, { credentials: "same-origin", ...opts,
    headers: opts.body && !(opts.body instanceof FormData) ? { "Content-Type": "application/json", ...(opts.headers || {}) } : opts.headers });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || (data.detail && JSON.stringify(data.detail)) || `Грешка ${res.status}`);
  return data;
}
function timelineHtml(tl) {
  if (!tl.length) return "";
  return `<ul class="timeline">${tl.map((m) => `<li><span class="who">${esc(m.author)}</span>
    ${m.status ? `<span class="muted"> · ${esc(m.status)}</span>` : ""} <span class="muted">· ${when(m.at)}</span>
    ${m.text ? `<div>${esc(m.text)}</div>` : ""}
    ${m.file ? `<div>📄 <a href="${esc(m.file.url)}">${esc(m.file.name)}</a></div>` : ""}</li>`).join("")}</ul>`;
}
const SKOPJE = [41.998, 21.425];
function baseMap(el, zoom = 12) {
  const map = L.map(el, { scrollWheelZoom: true }).setView(SKOPJE, zoom);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' }).addTo(map);
  return map;
}

// Delete a finished item: a trash button that asks for confirmation in place first.
const TRASH_SVG = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13M10 11v6M14 11v6"/></svg>`;
const trashButton = (url, what) =>
  `<button class="trash" type="button" title="Избриши" aria-label="Избриши ${esc(what)}" onclick="event.stopPropagation(); askDelete(this, '${url}')">${TRASH_SVG}</button>`;
function askDelete(btn, url) {
  const box = document.createElement("span");
  box.className = "confirm-del"; box.onclick = (e) => e.stopPropagation();
  box.innerHTML = `<span>Да се избрише од листата? Не може да се врати.</span>
    <button type="button" class="small danger">Избриши</button><button type="button" class="small">Откажи</button>`;
  const [yes, no] = box.querySelectorAll("button");
  no.onclick = () => box.replaceWith(btn);
  yes.onclick = async () => {
    yes.disabled = true;
    try { await api(url, { method: "DELETE" }); if (typeof afterDelete === "function") afterDelete(); }
    catch (e) { alert(e.message); box.replaceWith(btn); }
  };
  btn.replaceWith(box); yes.focus();
}

// Pagination: 10, 50 or 100 per page. The page size is remembered per list in this browser.
const PAGE_SIZES = [10, 50, 100];
const pagers = {};
function pager(id) {
  return pagers[id] ||= { size: PAGE_SIZES.includes(+localStorage.getItem("page-" + id)) ? +localStorage.getItem("page-" + id) : 10,
    page: 0, rerender: () => {} };
}
// Returns this page's slice of the list and the pager bar to put under it.
function paged(id, list, rerender) {
  const p = pager(id); p.rerender = rerender;
  const pages = Math.max(1, Math.ceil(list.length / p.size));
  p.page = Math.max(0, Math.min(p.page, pages - 1));
  const from = p.page * p.size, items = list.slice(from, from + p.size);
  if (!list.length) return { items, html: "" };
  const html = `<div class="pager">
    <label>По <select onchange="pageSize('${id}', this.value)">${PAGE_SIZES.map((n) =>
      `<option value="${n}" ${n === p.size ? "selected" : ""}>${n}</option>`).join("")}</select> на страна</label>
    <span class="muted">${from + 1}–${from + items.length} од ${list.length}</span>
    ${pages > 1 ? `<span class="pages">
      <button class="small" onclick="pageGo('${id}', -1)" ${p.page === 0 ? "disabled" : ""} aria-label="Претходна страна">‹</button>
      <span>Страна ${p.page + 1} од ${pages}</span>
      <button class="small" onclick="pageGo('${id}', 1)" ${p.page >= pages - 1 ? "disabled" : ""} aria-label="Следна страна">›</button></span>` : ""}
  </div>`;
  return { items, html };
}
function pageGo(id, delta) { const p = pager(id); p.page += delta; p.rerender(); pageTop(id); }
function pageSize(id, size) {
  const p = pager(id); p.size = +size; p.page = 0; localStorage.setItem("page-" + id, size); p.rerender();
}
function pageReset(id) { pager(id).page = 0; }
// Shows the page holding the item at this index of the (sorted, filtered) list.
function pageTo(id, index) { if (index >= 0) { const p = pager(id); p.page = Math.floor(index / p.size); } }
function pageTop(id) { document.querySelector(`[data-pager="${id}"]`)?.scrollIntoView({ behavior: "smooth", block: "start" }); }

// Dark / light mode: the device's setting at first, then the citizen's or clerk's own choice.
const THEME_ICONS = {
  dark: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>',
  light: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>',
};
function setTheme(t) {
  document.documentElement.dataset.theme = t;
  const b = document.querySelector(".theme-toggle");
  if (b) {
    b.innerHTML = THEME_ICONS[t];
    b.title = b.ariaLabel = t === "dark" ? "Светла тема" : "Темна тема";
  }
}
(() => {
  const header = document.querySelector("header.top");
  if (!header) return;
  const b = document.createElement("button");
  b.type = "button"; b.className = "theme-toggle";
  b.onclick = () => {
    const t = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    localStorage.setItem("theme", t); setTheme(t);
  };
  header.appendChild(b);
  setTheme(document.documentElement.dataset.theme || "light");
})();
