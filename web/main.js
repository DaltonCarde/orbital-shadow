// ---- page: region switcher, live clock, keys, export, copy, picture viewer ----
// The clock runs live while the saved tracks cover now. The demo (and any map older than its tracks) replays
// from the moment its data was saved instead, so its satellites still move and its countdowns still count.
const pageStart = Date.now();
const live = !DATA.notice && pageStart >= T0 && pageStart <= TEND;
const clock = () => live ? Date.now() : Date.parse(DATA.now) + (Date.now() - pageStart);

function say(text, btn) {  // brief feedback on the button, and for screen readers
  $("say").textContent = text;
  if (!btn) return;
  btn.textContent = text;
  clearTimeout(btn.reset); btn.reset = setTimeout(() => { btn.textContent = btn.dataset.label; }, 1600);
}

// region switcher: bundled regions show real pictures; the other presets show passes predicted over their centre
const bundled = Object.keys(DATA.regions);
function fillSwitcher() {
  const sel = $("region");
  const add = (parent, value, text) => { const o = h("option", { value }, parent, text); return o; };
  add(sel, "world", "World");
  const real = h("optgroup", { label: "Real pictures (bundled)" }, sel);
  const guess = h("optgroup", { label: "Predicted passes only" }, sel);
  for (const r of DATA.presets) add(bundled.includes(r.key) ? real : guess, r.key, r.title);
  if (bundled.includes("custom")) add(real, "custom", DATA.regions.custom.region);
  if (!guess.children.length) guess.remove();
}
function remember(hash) {  // the address keeps the view, so a reload or a shared link opens it again
  try { history.replaceState(null, "", hash); }
  catch (err) { console.warn("This page can't keep the view in its address here:", err); }  // e.g. a data: preview
}
function go(key) {
  remember(`#${key}`);
  $("region").value = key;
  $("coords").value = "";
  $("goto-error").hidden = true; $("coords").removeAttribute("aria-invalid");
  if (key === "world") showWorld(null);
  else if (bundled.includes(key)) showRegion(key);
  else {
    const r = DATA.presets.find((x) => x.key === key);
    showWorld({ lat: (r.box[0] + r.box[1]) / 2, lon: (r.box[2] + r.box[3]) / 2, title: r.title, key, box: r.box });
  }
  tick();
}
$("region").addEventListener("change", (e) => go(e.target.value));
function parsePoint(text) {  // "27.6, -82.8" -> [27.6, -82.8], or null
  const parts = text.trim().split(/[\s,;]+/).map(Number);
  const [lat, lon] = parts;
  const ok = parts.length === 2 && Number.isFinite(lat) && Number.isFinite(lon) && Math.abs(lat) <= 85 && Math.abs(lon) <= 180;
  return ok ? [lat, lon] : null;
}
function goPoint(lat, lon) {
  remember(`#${lat},${lon}`);
  $("coords").value = `${lat}, ${lon}`;
  $("goto-error").hidden = true; $("coords").removeAttribute("aria-invalid");
  $("region").value = "world";
  showWorld({ lat, lon, title: `${lat.toFixed(2)}, ${lon.toFixed(2)}` });
  tick();
}
$("goto").addEventListener("submit", (e) => {
  e.preventDefault();
  const at = parsePoint($("coords").value);
  if (at) { goPoint(...at); closeMenus(); $("locate").focus(); return; }
  $("goto-error").textContent = "Type a latitude (-85 to 85) and a longitude (-180 to 180), like 27.6, -82.8";
  $("goto-error").hidden = false; $("coords").setAttribute("aria-invalid", "true");
});

function tick() {
  const now = clock();
  const [text, overhead] = mode === "world" ? worldTick(now) : regionTick(now);
  $("countdown").textContent = text;
  $("stamp").textContent = (live ? "Built " : DATA.notice ? "Demo replay · " : "Replay · ") + DATA.built;
  $("countdown").classList.toggle("now", overhead);
}
setInterval(tick, 1000);

// map pointer: drag to pan, wheel to zoom, hover for a tip, click a ship or satellite to pick it
function nearest(e, radius = 14) {  // a finger is wider than a 3 px dot: take the closest dot within `radius` px
  const d = e.target.dataset || {};
  if (d.i !== undefined || d.s !== undefined) return d;
  const ctm = svg.getScreenCTM();
  const spots = mode === "world" ? wNodes.map((n, s) => [n.dot, { s }]) : shipNodes.map((n, i) => [n, { i }]);
  let best = {}, bestD = radius * radius;
  for (const [node, tag] of spots) {
    if (node.style.display === "none") continue;
    const dx = ctm.a * node.cx.baseVal.value + ctm.e - e.clientX, dy = ctm.d * node.cy.baseVal.value + ctm.f - e.clientY;
    if (dx * dx + dy * dy < bestD) { bestD = dx * dx + dy * dy; best = tag; }
  }
  return best;
}
function toMap(evt) {
  const pt = new DOMPoint(evt.clientX, evt.clientY).matrixTransform(svg.getScreenCTM().inverse());
  return [pt.x, pt.y];
}
svg.addEventListener("wheel", (e) => { e.preventDefault(); const [x, y] = toMap(e); zoom(e.deltaY > 0 ? 1.2 : 1 / 1.2, x, y); }, { passive: false });
let drag = null;
svg.addEventListener("pointerdown", (e) => { drag = { sx: e.clientX, sy: e.clientY, vb: { ...vb }, moved: false, id: e.pointerId }; });
svg.addEventListener("pointermove", (e) => {
  const [mx,my] = toMap(e);
  const lat = -my / S, lon = mx / (K * S);
  $("position").textContent = Math.abs(lat) <= 90 && Math.abs(lon) <= 180
    ? `${Math.abs(lat).toFixed(3)}°${lat < 0 ? "S" : "N"}  ${Math.abs(lon).toFixed(3)}°${lon < 0 ? "W" : "E"}` : "";
  if (drag) {
    const ctm = svg.getScreenCTM();
    if (Math.abs(e.clientX - drag.sx) + Math.abs(e.clientY - drag.sy) > 3) {
      if (!drag.moved) { svg.setPointerCapture(drag.id); svg.classList.add("dragging"); }
      drag.moved = true; tip.hidden = true;
    }
    if (drag.moved) { vb = { ...vb, x: drag.vb.x - (e.clientX - drag.sx) / ctm.a, y: drag.vb.y - (e.clientY - drag.sy) / ctm.d }; applyView(); }
    return;
  }
  const d = nearest(e);
  svg.classList.toggle("hot", d.i !== undefined || d.s !== undefined);
  if (d.s !== undefined && mode === "world") tip.textContent = prettyName(W.sats[+d.s].name);
  else if (d.i !== undefined && mode === "region") {
    const s = R.ships[+d.i], speed = `${s[3] === null ? "speed unknown" : s[3] + " kn"}`;
    tip.textContent = s[6] === "plane" ? `${label(s)} · ${speed} · now, not counted`
      : `${label(s)}${(s[6] || "ship") === "ship" ? ` · ${speed}` : ""} · ${s[4].length} picture${s[4].length === 1 ? "" : "s"}`
        + (isSilent(s) ? " · AIS silence" : "");
  } else { tip.hidden = true; return; }
  const box = wrap.getBoundingClientRect();
  tip.style.left = `${Math.min(e.clientX - box.left + 12, box.width - 220)}px`;
  tip.hidden = false;
  const y = e.clientY - box.top;
  tip.style.top = (y + 12 + tip.offsetHeight > box.height ? Math.max(0, y - 12 - tip.offsetHeight) : y + 12) + "px";
});
svg.addEventListener("pointerup", (e) => {
  const wasDrag = drag && drag.moved, d = nearest(e, e.pointerType === "mouse" ? 8 : 16);
  drag = null; svg.classList.remove("dragging");
  tip.hidden = true;
  if (wasDrag) return;
  if (mode === "region" && d.i !== undefined) pickShip(+d.i);
  if (mode === "world" && d.s !== undefined) pickWorld({ sat: +d.s });
});
svg.addEventListener("pointercancel", () => { drag = null; svg.classList.remove("dragging"); });
svg.addEventListener("pointerleave", () => { $("position").textContent = ""; tip.hidden = true; svg.classList.remove("hot"); });

// keys: on the map, arrows pan and +/- zoom; elsewhere Left/Right step through the passes; Esc resets
wrap.addEventListener("keydown", (e) => {
  const step = vb.w * 0.1;
  const moves = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
  if (moves[e.key]) { vb.x += moves[e.key][0]; vb.y += moves[e.key][1]; applyView(); e.preventDefault(); e.stopPropagation(); }
  else if (e.key === "+" || e.key === "=") zoom(1 / 1.3);
  else if (e.key === "-") zoom(1.3);
});
function reset() {
  if (mode === "world") { pickWorld(null); fitWorld(); } else { pickPass(null); fitRegion(); }
}
function stepPass(dir) {
  if (!shownList.length) return;
  const current = mode === "world" ? (wpicked && (point ? wpicked.pass : wpicked.sat)) : picked;
  const at = shownList.findIndex((p) => p.i === current);
  const next = shownList[at < 0 ? (dir > 0 ? 0 : shownList.length - 1) : (at + dir + shownList.length) % shownList.length];
  if (mode === "world") pickWorld(point ? { pass: next.i } : { sat: next.i }); else pickPass(next.i);
  showInList();
}
document.addEventListener("keydown", (e) => {
  if (document.querySelector("dialog[open]")) return;
  if (e.key === "Escape" && document.querySelector(".menu:not([hidden])")) {
    closeMenus(true); return;
  }
  if (e.defaultPrevented || (e.target instanceof Element && e.target.closest("input, select, textarea"))) return;
  if (e.key === "Escape") {
    if (smallMap.matches && !$("legend").hidden) showLegend(false); else reset();
  }
  else if (e.key === "ArrowLeft" || e.key === "ArrowRight") { stepPass(e.key === "ArrowRight" ? 1 : -1); e.preventDefault(); }
});
$("zin").addEventListener("click", () => zoom(1 / 1.3));
$("zout").addEventListener("click", () => zoom(1.3));
$("zfit").addEventListener("click", () => (mode === "world" ? fitWorld() : fitRegion()));
$("clear").addEventListener("click", reset);
$("wide").addEventListener("click", () => {
  showWide = !showWide;
  $("wide").setAttribute("aria-pressed", String(showWide));
  reset();
});
$("planes").addEventListener("click", () => {
  showPlanes = !showPlanes;
  $("planes").setAttribute("aria-pressed", String(showPlanes));
  drawRegion();
});
$("reach").addEventListener("click", () => {
  showReach = !showReach;
  $("reach").setAttribute("aria-pressed", String(showReach));
  if (showReach && view !== "next") document.querySelector('.tab[data-view="next"]').click();  // reach strips are only upcoming
  else reset();
});
document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => {
  if (view === b.dataset.view) return;
  view = b.dataset.view;
  document.querySelectorAll(".tab").forEach((t) => t.setAttribute("aria-pressed", String(t === b)));
  $("list").scrollTop = 0;
  reset();
}));
new ResizeObserver(applyView).observe(wrap);

// quicklook viewer: the pass's previews, large, one after another (they load from Copernicus only when shown)
let shots = [], shot = 0, shotPass = null;
function openViewer(p, list, i) { shots = list; shotPass = p; showShot(i); $("viewer").showModal(); }
function showShot(i) {
  shot = (i + shots.length) % shots.length;
  const x = shots[shot];
  $("viewer-h").textContent = `${prettyName(shotPass.sat)} · ${when(shotPass.t)} UTC · ${shot + 1} of ${shots.length}`;
  $("v-img").hidden = false; $("v-img").src = x.quicklook; $("v-img").alt = `Quicklook of ${x.name}`;
  $("v-cap").textContent = `${x.name.replace(/\.SAFE$/, "")}: ${ships(x.ships)} inside. Quicklooks are rough previews, not map-aligned.`;
  $("v-prev").hidden = $("v-next").hidden = shots.length < 2;
}
$("v-prev").addEventListener("click", () => showShot(shot - 1));
$("v-next").addEventListener("click", () => showShot(shot + 1));
$("v-close").addEventListener("click", () => $("viewer").close());
$("v-img").addEventListener("error", () => { $("v-img").hidden = true; $("v-cap").textContent = "This quicklook needs an internet connection."; });
$("viewer").addEventListener("keydown", (e) => {
  if (e.key === "ArrowLeft") showShot(shot - 1);
  if (e.key === "ArrowRight") showShot(shot + 1);
});

// export the map as a PNG (the SVG drawn with the page's own style), and copy a one-paragraph summary
function summaryText() {
  return `OrbitalShadow ${DATA.version}, ${$("scope").textContent} (built ${DATA.built}): ${$("finding").textContent}`
    + ` ${$("countdown").textContent}.` + (DATA.notice ? " Demo snapshot." : live ? "" : " Replaying saved time.");
}
async function copyText(text) {
  if (navigator.clipboard) return navigator.clipboard.writeText(text);
  // pages browsers treat as not secure have no clipboard API: fall back to the classic copy command
  const area = h("textarea", { readonly: "", "aria-hidden": "true", style: "position:fixed;top:0;opacity:0" }, document.body, text);
  area.select();
  const ok = document.execCommand("copy");
  area.remove();
  if (!ok) throw new Error("the browser refused the copy command");
}
$("copy").addEventListener("click", async () => {
  try { await copyText(summaryText()); say("Copied", $("copy")); }
  catch (err) { console.error(err); say("Copy failed", $("copy")); }  // clipboard blocked by the browser
});
$("export").addEventListener("click", () => {
  const w = svg.clientWidth, hgt = svg.clientHeight, dpr = window.devicePixelRatio || 1, band = 30;
  const copy = svg.cloneNode(true);
  copy.setAttribute("width", w); copy.setAttribute("height", hgt);
  const style = document.createElementNS(NS, "style");
  style.textContent = document.querySelector("style").textContent;  // :root inside an SVG image is the <svg> itself
  copy.insertBefore(style, copy.firstChild);
  const img = new Image();
  img.onload = () => {
    const out = h("canvas"), g = out.getContext("2d"), css = getComputedStyle(document.documentElement);
    out.width = w * dpr; out.height = (hgt + band) * dpr;
    g.scale(dpr, dpr);
    g.drawImage(img, 0, 0, w, hgt);
    g.fillStyle = css.getPropertyValue("--surface"); g.fillRect(0, hgt, w, band);
    g.fillStyle = css.getPropertyValue("--muted"); g.font = `12px ${css.getPropertyValue("--font")}`;
    g.fillText(`OrbitalShadow · ${$("scope").textContent} · ${$("countdown").textContent}`, 12, hgt + 20);
    out.toBlob((blob) => {
      if (!blob) { say("Export failed", $("export")); return; }
      const link = h("a", { download: `orbitalshadow_${$("scope").textContent.replace(/\W+/g, "-").toLowerCase()}.png` });
      link.href = URL.createObjectURL(blob);
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
      say("Saved", $("export"));
    }, "image/png");
  };
  img.onerror = () => say("Export failed", $("export"));
  img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(new XMLSerializer().serializeToString(copy));
});

// One open toolbar panel at a time. Dialog focus and Escape are handled natively.
function closeMenus(restore = false) {
  for (const button of document.querySelectorAll(".popup > button")) {
    const panel = $(button.getAttribute("aria-controls"));
    if (restore && !panel.hidden) button.focus();
    panel.hidden = true;
    button.setAttribute("aria-expanded", "false");
  }
}
for (const button of document.querySelectorAll(".popup > button")) {
  button.addEventListener("click", () => {
    const panel = $(button.getAttribute("aria-controls")), open = panel.hidden;
    closeMenus();
    panel.hidden = !open;
    button.setAttribute("aria-expanded", String(open));
    if (open && panel === $("goto")) $("coords").focus();
  });
}
document.addEventListener("pointerdown", e => { if (!e.target.closest(".popup")) closeMenus(); });
document.addEventListener("focusin", e => { if (!e.target.closest(".popup")) closeMenus(); });
for (const [id, panel] of Object.entries({overview:"report",status:"report",guide:"help",inspect:"details"})) {
  $(id).addEventListener("click", () => {
    $(panel).showModal();
    $(panel).scrollTop = 0;
  });
}
for (const button of document.querySelectorAll(".dismiss")) button.onclick = () => button.closest("dialog").close();
for (const dialog of document.querySelectorAll("dialog")) dialog.addEventListener("click", e => {
  if (e.target !== dialog) return;
  const r = dialog.getBoundingClientRect();
  if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) dialog.close();
});
const smallMap = matchMedia("(max-width: 1000px)");
function showLegend(open) {
  $("legend").hidden = !open;
  $("key-toggle").setAttribute("aria-expanded", String(open));
}
$("key-toggle").onclick = () => showLegend($("legend").hidden);
smallMap.addEventListener("change", () => showLegend(!smallMap.matches));
showLegend(!smallMap.matches);

$("version").textContent = DATA.version;
fillSwitcher();
let asked = "";  // a shared link: #tampa-gulf or #27.6,-82.8
try { asked = decodeURIComponent(location.hash.slice(1)); }
catch (err) { console.warn("Ignoring a damaged link:", location.hash, err); }  // e.g. "#%": open the usual view
const known = ["world", ...bundled, ...DATA.presets.map((r) => r.key)];
if (parsePoint(asked)) goPoint(...parsePoint(asked));
else go(known.includes(asked) ? asked : DATA.start);
