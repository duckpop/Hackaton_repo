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
  speak(`${title.replace("✓", "")}. ${detail || ""}`);
  let b = $("banner");
  if (!b) { b = document.createElement("div"); b.id = "banner"; b.setAttribute("role", "status"); b.setAttribute("aria-live", "polite"); document.body.appendChild(b);
    b.onclick = () => b.classList.remove("show"); }
  b.className = "banner " + kind;
  b.innerHTML = `<b>${esc(title)}</b>${detail ? `<span>${esc(detail)}</span>` : ""}`;
  void b.offsetWidth; b.classList.add("show");
  clearTimeout(bannerTimer); bannerTimer = setTimeout(() => b.classList.remove("show"), kind === "ok" ? 7000 : 10000);
}
const LOC = { landmark: "објект од текстот", address: "адреса од текстот", street: "улица од текстот", text: "место од текстот", pin: "од пинот", browser: "од пинот", account: "од адресата на сметката" };
const streetLabel = (r) => r.street ? `${r.street}${r.house_number ? " " + r.house_number : ""}` : "";

// Draws where a message is located: the house as a pin, a street as its whole length, else a circle.
function drawLocation(r, layer, final) {
  layer.clearLayers();
  const color = final ? "#b3261e" : "#1f6feb";
  const label = (final ? "Тука е заведено: " : "Препознаено: ") +
    (streetLabel(r) || (r.landmark ? "кај " + r.landmark : "") || r.place || r.municipality_name || "") + ((r.location_source || r.source) === "address" && !r.exact ? " (најблиску)" : "");
  let bounds = null;
  const isAddr = ["address", "landmark"].includes(r.location_source || r.source);  // a known house: a pin; else the whole street
  if (r.street_lines || r.lines) {
    const lines = r.street_lines || r.lines;
    const pl = L.polyline(lines, { color, weight: isAddr ? 4 : 7, opacity: isAddr ? 0.45 : 0.75, dashArray: final ? null : "8 6" }).addTo(layer);
    bounds = pl.getBounds();
    if (!isAddr) pl.bindTooltip(label, { sticky: true });
  }
  if (isAddr) {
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
  if (["address", "street", "landmark", "text"].includes(r.source)) {
    placed.clearLayers();
    drawLocation(r, preview, false);
    const what = r.source === "address" ? `адреса ${streetLabel(r)}${r.exact ? "" : " (најблискиот познат број)"}`
      : r.source === "street" ? `улица ${streetLabel(r)} (цела улица)`
      : r.source === "landmark" ? `кај ${r.landmark}` : r.place || r.municipality_name;
    $("locinfo").innerHTML = `📍 Препознаено во текстот: <b>${esc(what)}</b>, Општина ${esc(r.municipality_name)}`;
  } else {
    preview.clearLayers();
    $("locinfo").textContent = r.source === "account" ? "Во текстот нема улица или место: ќе се користи пинот или адресата од сметката." : "";
  }
}
$("text").addEventListener("input", schedulePreview);
function showProfile(me) {
  if (me.home) map.setView(me.home, 14);
  voiceMode = !!me.voice;
  document.body.classList.toggle("voice-mode", voiceMode);
  if (voiceMode) $("mic").focus();
  $("profile").innerHTML = `Сметка: <b>${esc(me.name)}</b> · ${esc(me.address)}, ${esc(me.municipality)} · ${esc(me.phone)}` +
    (me.voice ? `<div class="voice-note">🔊 Говорен режим: притиснете го микрофонот (или Enter), почекајте звучен сигнал и кажете што ви треба.
      Снимањето запира само по 2 секунди тишина, а текстот ви се чита за проверка.</div>` : "");
}
function renderResult(r) {
  if (!r.items.length) { $("result").innerHTML = `<div class="entry">${esc(r.message)}</div>`; return; }
  const byId = Object.fromEntries(lastItems.map((i) => [i.id, i]));
  const loc = LOC[r.location_source] || null;
  $("result").innerHTML = `<div class="muted" style="margin-bottom:6px">Разбравме ${r.items.length === 1 ? "едно нешто" : r.items.length + " работи"}
    ${loc && r.municipality ? ` · локација ${loc}: ${r.street ? esc(streetLabel(r)) + ", " : r.landmark ? "кај " + esc(r.landmark) + ", " : r.place ? esc(r.place) + ", " : ""}Општина ${esc(r.municipality_name || "")}` : ""} · <span class="chip">${esc(r.method)}</span></div>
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
  const open = new Set([...document.querySelectorAll("#items textarea")].filter((t) => t.value).map((t) => t.dataset.id));
  if (open.size) return; // do not wipe a reply being typed
  renderItems();
}

// Sorting and filtering of the citizen's own list, remembered in this browser.
const myView = Object.assign({ sort: "newest", show: "all", kind: "all" }, JSON.parse(localStorage.getItem("my-view") || "{}"));
const FINISHED = ["resolved", "done", "rejected", "instant"];
const ts = (iso) => new Date(iso).getTime();
const lastChange = (it) => Math.max(ts(it.created_at), ...it.timeline.map((m) => ts(m.at)));
// "status": what waits on the citizen first (a question from the institution), then open ones, then finished.
const statusRank = (it) => it.status === "needs_info" ? 0 : FINISHED.includes(it.status) ? 2 : 1;
const MY_SORTS = {
  newest: (a, b) => ts(b.created_at) - ts(a.created_at),
  oldest: (a, b) => ts(a.created_at) - ts(b.created_at),
  updated: (a, b) => lastChange(b) - lastChange(a),
  status: (a, b) => statusRank(a) - statusRank(b) || lastChange(b) - lastChange(a),
};
for (const [id, k] of [["mysort", "sort"], ["myshow", "show"], ["mykind", "kind"]]) {
  $(id).value = myView[k];
  $(id).onchange = (e) => { myView[k] = e.target.value; localStorage.setItem("my-view", JSON.stringify(myView)); pageReset("mine"); renderItems(); };
}
function renderItems() {
  $("mytools").hidden = !lastItems.length;
  if (!lastItems.length) { $("items").innerHTML = `<div class="empty">Сè уште немате пријави или барања.</div>`; return; }
  const list = lastItems.filter((it) =>
    (myView.show === "all" || (myView.show === "closed") === FINISHED.includes(it.status)) &&
    (myView.kind === "all" || (myView.kind === "issue") === (it.kind === "issue")))
    .sort(MY_SORTS[myView.sort] || MY_SORTS.newest);
  $("myshown").textContent = `${list.length} од ${lastItems.length}`;
  if (!list.length) { $("items").innerHTML = `<div class="empty">Нема ништо за овој приказ.</div>`; return; }
  const pg = paged("mine", list, renderItems);
  $("items").innerHTML = `<div data-pager="mine"></div>` + pg.items.map((it) => `
    <div class="entry">
      <div class="head"><div><h3>${esc(it.title)}</h3>
        <div class="meta muted">${esc(it.institution)}${it.municipality ? " · " + esc(it.municipality) : ""} · ${when(it.created_at)}</div></div>
        <div class="row"><span class="pill ${it.status}">${esc(it.status_label)}</span>
          ${["resolved", "done", "rejected", "instant"].includes(it.status) ? trashButton(`/api/my/items/${it.id}`, it.title) : ""}</div></div>
      <p class="quote">${esc(it.text)}</p>
      ${it.incident && it.incident.reports > 1 ? `<div class="meta muted">Уште ${it.incident.reports - 1} граѓани го пријавија истиот проблем.</div>` : ""}
      ${it.template_url ? `<div class="meta"><a href="${it.template_url}" target="_blank">Отвори образец и упатство →</a></div>` : ""}
      ${timelineHtml(it.timeline)}
      ${it.status === "needs_info" ? `<div class="actions"><textarea data-id="${it.id}" placeholder="Вашиот одговор до институцијата"></textarea>
        <div class="row end"><button class="primary small" onclick="sendReply(${it.id})">Одговори</button></div></div>` : ""}
    </div>`).join("") + pg.html;
}
function afterDelete() { lastKey = null; loadItems(); }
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
// ---- Voice account helpers: beep before listening, read the text back after ----
let voiceMode = false, audioCtx = null;
function beep(freq = 880, ms = 180, times = 1) {
  audioCtx ||= new (window.AudioContext || window.webkitAudioContext)();
  const ctx = audioCtx; let t = ctx.currentTime + 0.02;
  for (let k = 0; k < times; k++) {
    const o = ctx.createOscillator(), g = ctx.createGain();
    o.type = "sine"; o.frequency.value = freq; o.connect(g); g.connect(ctx.destination);
    g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.35, t + 0.02);
    g.gain.exponentialRampToValueAtTime(0.0001, t + ms / 1000);
    o.start(t); o.stop(t + ms / 1000 + 0.02); t += ms / 1000 + 0.08;
  }
  return new Promise((r) => setTimeout(r, (t - ctx.currentTime) * 1000 + 30));
}
// Browser voice when OmniVoice is unavailable. Few systems have a Macedonian voice (Edge's online
// "Macedonian (North Macedonia)" voices do), so the closest language that is installed reads the text,
// spelled the way that language would say the Macedonian sounds. Russian only as the last resort: its
// vowel reduction and soft "е" are what makes it sound Russian.
const VOICE_ORDER = ["mk", "sr", "bg", "hr", "bs", "sh", "sl", "cs", "sk", "pl", "ru"];
const LATIN = { а: "a", б: "b", в: "v", г: "g", д: "d", ѓ: "đ", е: "e", ж: "ž", з: "z", ѕ: "dz", и: "i", ј: "j", к: "k",
  л: "l", љ: "lj", м: "m", н: "n", њ: "nj", о: "o", п: "p", р: "r", с: "s", т: "t", ќ: "ć", у: "u", ф: "f", х: "h",
  ц: "c", ч: "č", џ: "dž", ш: "š" };
const SPELL = {
  mk: {},
  sr: { ѓ: "ђ", ќ: "ћ", ѕ: "дз" },
  bg: { ѓ: "гь", ќ: "кь", ѕ: "дз", џ: "дж", љ: "ль", њ: "нь", ј: "й" },
  ru: { ѓ: "гь", ќ: "кь", ѕ: "дз", џ: "дж", љ: "ль", њ: "нь", ј: "й", е: "э" },
  hr: LATIN, bs: LATIN, sh: LATIN,
  sl: { ...LATIN, ѓ: "dž", ќ: "č" },
  cs: { ...LATIN, ѓ: "dž", ќ: "č", њ: "ň" },
  sk: { ...LATIN, ѓ: "dž", ќ: "č", њ: "ň", љ: "ľ" },
  pl: { ...LATIN, в: "w", ѓ: "dź", ж: "ż", љ: "l", њ: "ń", ч: "cz", џ: "dż", ш: "sz" },
};
function spellFor(lang, text) {
  const map = SPELL[lang] || {};
  return [...text].map((ch) => {
    const low = ch.toLowerCase(), out = map[low];
    if (out === undefined) return ch;
    return ch === low ? out : out.charAt(0).toUpperCase() + out.slice(1);
  }).join("");
}
function pickVoice() {
  const vs = window.speechSynthesis ? speechSynthesis.getVoices() : [];
  const nice = (v) => (/natural|online|google|neural/i.test(v.name) ? 0 : 1);  // better-sounding voices first
  for (const lang of VOICE_ORDER) {
    const found = vs.filter((x) => x.lang.toLowerCase().replace("_", "-").split("-")[0] === lang).sort((a, b) => nice(a) - nice(b));
    if (found.length) return { voice: found[0], lang };
  }
  return null;
}
let currentAudio = null;
async function speak(text) {
  if (!voiceMode || !text) return;
  if (currentAudio) { currentAudio.pause(); currentAudio = null; }
  speechSynthesis?.cancel();
  try {  // the gateway's Macedonian TTS when it works, otherwise the browser's own voice
    const res = await fetch("/api/speak", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }) });
    if (res.ok) {
      currentAudio = new Audio(URL.createObjectURL(await res.blob()));
      await currentAudio.play();
      return new Promise((r) => { currentAudio.onended = r; });
    }
  } catch (e) { /* fall back below */ }
  if (!window.speechSynthesis) return;
  return new Promise((r) => {
    const pick = pickVoice();
    const u = new SpeechSynthesisUtterance(pick ? spellFor(pick.lang, text) : text);
    u.lang = pick ? pick.voice.lang : "mk-MK"; if (pick) u.voice = pick.voice; u.rate = 0.95;
    u.onend = r; u.onerror = r; speechSynthesis.speak(u);
  });
}
if (window.speechSynthesis) speechSynthesis.onvoiceschanged = () => {};

// ---- Recording: stops by itself after 2 s of silence once speech was heard ----
const SILENCE_MS = 2000, NO_SPEECH_MS = 8000, QUIET = "Тишина… завршувам за момент";
let micLevel = null;
function watchLevel(stream, onSilence) {
  const ctx = new (window.AudioContext || window.webkitAudioContext)(), an = ctx.createAnalyser();
  ctx.createMediaStreamSource(stream).connect(an); an.fftSize = 1024;
  const buf = new Uint8Array(an.fftSize), t0 = performance.now(), floor = [];
  let heardMs = 0, lastVoice = 0, last = t0, fired = false;
  const tick = () => {
    an.getByteTimeDomainData(buf);
    let sum = 0, peak = 0;
    for (const v of buf) { const x = (v - 128) / 128; sum += x * x; peak = Math.max(peak, Math.abs(x)); }
    const rms = Math.sqrt(sum / buf.length), now = performance.now(), dt = now - last; last = now;
    if (now - t0 < 300) floor.push(rms);  // the first 300 ms set the room's noise level
    // The quietest moment of the first 300 ms is the room's noise (capped, in case speech starts at once).
    const noise = floor.length ? Math.min(...floor) : 0.01;
    const voiced = now - t0 >= 300 && rms > Math.max(0.02, Math.min(noise * 3, 0.05));
    if (voiced) { heardMs += dt; lastVoice = now; }
    $("mic").style.setProperty("--level", Math.min(1, peak * 2.5).toFixed(2));
    if (!fired && heardMs > 250 && now - lastVoice > SILENCE_MS) { fired = true; onSilence("silence"); }
    else if (!fired && heardMs <= 250 && now - t0 > NO_SPEECH_MS) { fired = true; onSilence("nothing"); }
    else if (heardMs > 250 && now - lastVoice > 600 && $("micinfo").textContent !== QUIET) $("micinfo").textContent = QUIET;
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
  catch (e) { micState("idle", "Нема пристап до микрофонот. Дозволете го во прелистувачот."); return speak("Нема пристап до микрофонот."); }
  if (voiceMode) { micState("busy", "Почнете да зборувате по звучниот сигнал."); await beep(880, 220); }  // beep, then listen
  const type = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"].find((t) => MediaRecorder.isTypeSupported(t)) || "";
  rec = new MediaRecorder(stream, type ? { mimeType: type } : undefined);
  let why = "button";
  const stopLevel = watchLevel(stream, (reason) => { why = reason; if (rec && rec.state === "recording") rec.stop(); });
  recChunks = [];
  rec.ondataavailable = (e) => e.data.size && recChunks.push(e.data);
  rec.onstop = async () => {
    stream.getTracks().forEach((t) => t.stop()); clearInterval(recTimer); stopLevel();
    const blob = new Blob(recChunks, { type: rec.mimeType || "audio/webm" }); rec = null;
    if (voiceMode) beep(660, 110, 2);  // two short beeps: stopped listening
    if (why === "nothing") { micState("idle", "Не слушнавме ништо. Обидете се повторно."); return speak("Не слушнав ништо. Притиснете го микрофонот и обидете се повторно."); }
    micState("busy", "Се препознава говорот…");
    try {
      const fd = new FormData(); fd.append("file", blob, "speech");
      const res = await fetch("/api/transcribe", { method: "POST", body: fd });
      const r = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(r.error || r.detail || "Говорот не може да се препознае.");
      if (!r.text) { micState("idle", "Не слушнавме ништо. Обидете се повторно."); return speak("Не слушнав ништо. Обидете се повторно."); }
      const t = $("text"); t.value = (t.value.trim() ? t.value.trim() + " " : "") + r.text;
      t.dispatchEvent(new Event("input"));  // refresh the location preview
      micState("idle", "Проверете го текстот и притиснете Испрати.");
      if (voiceMode) {
        $("send").focus();
        await speak(`Го запишав следното: ${t.value}. Ако е точно, притиснете Испрати. За да снимите повторно, притиснете го микрофонот.`);
      } else t.focus();
    } catch (e) { micState("idle", e.message); speak(e.message); }
  };
  rec.start(); recStart = Date.now();
  micState("rec", voiceMode ? "Слушам… зборувајте. Запирам сам по 2 секунди тишина." : "Слушам… запирам сам по 2 s тишина (или притиснете за крај)");
  recTimer = setInterval(() => {
    const s = Math.round((Date.now() - recStart) / 1000);
    if (s >= MAX_REC_S) return rec && rec.stop();
  }, 500);
}
$("mic").onclick = () => (rec ? rec.stop() : startRec());
micState("idle");

loadAccounts();
setInterval(loadItems, 8000);
