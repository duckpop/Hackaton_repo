// Shared helpers for both windows.
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const when = (iso) => {
  const d = new Date(iso), mins = Math.round((Date.now() - d) / 60000);
  if (mins < 1) return "сега";
  if (mins < 60) return `пред ${mins} мин`;
  if (mins < 48 * 60) return `пред ${Math.floor(mins / 60)} ч`;
  return d.toLocaleDateString("mk-MK");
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
