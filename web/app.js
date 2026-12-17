// ---- shared: helpers, map frame, pan and zoom ----
const NS = "http://www.w3.org/2000/svg";
const S = 100;  // map units per degree
const $ = (id) => document.getElementById(id);
const svg = $("map"), wrap = $("wrap"), tip = $("tip");
let K = 1;  // squeeze longitude by cos(latitude) so a region isn't stretched sideways; 1 on the world map
const proj = (lat, lon) => [lon * K * S, -lat * S];
let mode = "region";  // "region": a bundled region with real pictures; "world": live tracks and predictions
let dots = [];  // [circle, radius in screen pixels]: kept the same size at every zoom

function el(tag, attrs = {}, parent = null, text = null) {
  const node = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (text !== null) node.textContent = text;
  if (parent) parent.appendChild(node);
  return node;
}
function h(tag, attrs = {}, parent = null, text = null) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (text !== null) node.textContent = text;
  if (parent) parent.appendChild(node);
  return node;
}
function safeUrl(url) { return typeof url === "string" && url.startsWith("https://") ? url : null; }
function ringPath(points, latFirst) {
  return points.map((p, i) => {
    const [x, y] = latFirst ? proj(p[0], p[1]) : proj(p[1], p[0]);
    return `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`;
  }).join("") + "Z";
}
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const pad2 = (n) => String(n).padStart(2, "0");
function when(t) {
  const d = new Date(t);
  return `${MONTHS[d.getUTCMonth()]} ${d.getUTCDate()} ${pad2(d.getUTCHours())}:${pad2(d.getUTCMinutes())}`;
}
function ago(iso) {  // from the page's clock (main.js), like the countdown, so an open page doesn't go stale
  const min = Math.round((new Date(iso) - clock()) / 60000);
  const abs = Math.abs(min), text = abs < 90 ? `${abs} min` : `${Math.round(abs / 60)} h`;
  return min < 0 ? `${text} ago` : `in ${text}`;
}
function duration(ms) {
  const min = Math.round(ms / 60000);
  return min < 60 ? `${min} min` : `${Math.floor(min / 60)} h ${pad2(min % 60)} min`;
}
function countdown(ms) {
  const s = Math.max(0, Math.round(ms / 1000));
  return `${pad2(Math.floor(s / 3600))}:${pad2(Math.floor(s / 60) % 60)}:${pad2(s % 60)}`;
}
function clearMap() {
  for (const id of ["g-labels", "g-land", "g-grid", "g-strips", "g-pics", "g-trail", "g-ships"]) $(id).replaceChildren();
  dots = [];
  $("position").textContent = "";
}
function drawLand(rings) { el("path", { d: rings.map((r) => ringPath(r, false)).join(""), class: "land" }, $("g-land")); }
function drawGrid(lat0, lat1, lon0, lon1, step) {
  for (let lat = Math.ceil(lat0 / step) * step; lat <= lat1; lat += step) {
    const [x0, y] = proj(lat, lon0), [x1] = proj(lat, lon1);
    el("line", { x1: x0, y1: y, x2: x1, y2: y, class: "gridline" }, $("g-grid"));
  }
  for (let lon = Math.ceil(lon0 / step) * step; lon <= lon1; lon += step) {
    const [x, y0] = proj(lat0, lon), [, y1] = proj(lat1, lon);
    el("line", { x1: x, y1: y0, x2: x, y2: y1, class: "gridline" }, $("g-grid"));
  }
}
function dot(lat, lon, radius, attrs, parent) {
  const [x, y] = proj(lat, lon);
  const node = el("circle", { cx: x.toFixed(1), cy: y.toFixed(1), r: radius, ...attrs }, parent);
  dots.push([node, radius]);
  return node;
}
function moveDot(node, lat, lon) {
  const [x, y] = proj(lat, lon);
  node.setAttribute("cx", x.toFixed(1)); node.setAttribute("cy", y.toFixed(1));
}

let vb = { x: 0, y: 0, w: 1, h: 1 };
function applyView() {
  svg.setAttribute("viewBox", `${vb.x} ${vb.y} ${vb.w} ${vb.h}`);
  const px = Math.max(vb.w / svg.clientWidth, vb.h / svg.clientHeight) || 1;  // map units per screen pixel
  for (const [node, radius] of dots) node.setAttribute("r", (radius * px).toFixed(2));
  positionLabels(px);
  const kmPerPx = px / S * 111.32;  // one map unit up or down is 1/S degree of latitude
  const nice = [10, 20, 50, 100, 200, 500, 1000, 2000, 5000].find((d) => d / kmPerPx >= 70) || 5000;
  $("scale").replaceChildren(document.createTextNode(`${nice} km`), h("i"));
  $("scale").lastChild.style.width = `${Math.round(nice / kmPerPx)}px`;
}
function zoomTo(points, pad = 0.15, min = 60) {
  if (!points.length) return;
  const xy = points.map(([lat, lon]) => proj(lat, lon));
  const xs = xy.map((p) => p[0]), ys = xy.map((p) => p[1]);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const w = Math.max(x1 - x0, min), hh = Math.max(y1 - y0, min);
  // Centre even a single target inside the minimum extent.
  vb = { x: (x0+x1)/2 - w*(0.5+pad), y: (y0+y1)/2 - hh*(0.5+pad), w: w * (1 + 2 * pad), h: hh * (1 + 2 * pad) };
  applyView();
}
function zoom(factor, cx = vb.x + vb.w / 2, cy = vb.y + vb.h / 2) {
  vb = { x: cx - (cx - vb.x) * factor, y: cy - (cy - vb.y) * factor, w: vb.w * factor, h: vb.h * factor };
  applyView();
}

// ---- region view: one bundled region, its targets, real pictures and strips ----
let R = null, view = "past", picked = null, pickedShip = null;
let passes = [], stripNodes = [], picNodes = [], shipNodes = [], shownList = [];
let counted = [], NOUN = "ship", NOUN_CAP = "Ship", showWide = false, showReach = false, showPlanes = true;
const KIND = { ship: "Ship", point: "Centre point", buoy: "NOAA station", plane: "Aircraft" };
const KIND_NAME = { radar: "Radar", optical: "Camera", wide: "Wide-view camera", reach: "Commercial radar" };
const label = (s) => s[6] === "point" ? KIND.point : `${KIND[s[6]] || "Ship"} ${s[6] === "plane" && s[7] ? s[7] : s[0]}`;
const ships = (n) => `${n} ${NOUN}${n === 1 ? "" : "s"}`;
// Sentinel and Landsat pictures are sharp enough to show a ship; the headline numbers count only those.
const sharp = (p) => p.kind === "radar" || p.kind === "optical";
// MODIS and VIIRS pass about 8 times a day and cover everything, and commercial radar reach is only potential,
// so both are listed only on request.
const listed = (p) => sharp(p) || (p.kind === "reach" ? showReach : showWide);
const extras = (s) => s[8] || {};  // ship history from the ship log: track, replayed positions, AIS silences
const silentFor = (s, n) => (extras(s).gaps || []).some((g) => g[2].includes(n));
const isSilent = (s) => (extras(s).gaps || []).length > 0;
function statusText() {
  return { imaged: "imaged", missed: `${NOUN}s outside picture`, none: "no picture", pending: "not published yet",
           unchecked: "not checked",
           next: "upcoming", overhead: "overhead now", reach: "potential reach",
           planned: "ESA plans a picture", unplanned: "not in ESA's plan" };
}
const STATUS_LONG = () => ({
  imaged: `The satellite took a picture on this pass, and the ${NOUN}s counted below sit inside it.`,
  missed: `The satellite took a picture on this pass, but none of these ${NOUN}s sit inside its outline.`,
  none: "No picture from this pass is in the catalogue: the sensor was off, or the files are missing.",
  pending: "Too recent: the picture may exist but is not in the catalogue yet.",
  unchecked: "Not checked: the picture catalogue couldn't be reached when this map was built. Rebuild the map later.",
  next: "A future pass: the strip shows where it can look. Whether the sensor will be switched on is not known yet.",
  overhead: "Overhead about now.",
  planned: `ESA's published plan has the radar switched on here: a picture of the ${NOUN}s counted below as inside ESA's plan is expected.`,
  unplanned: `ESA's published plan has no picture over these ${NOUN}s on this pass, so the radar is likely off. `
    + "Plans can still change at short notice.",
  reach: "Potential reach, not a confirmed picture: the strip shows how far this satellite could look if its owner "
    + "pointed it here. Commercial pictures are taken to order, and whether one was taken is not public.",
});

function showRegion(key) {
  mode = "region"; R = DATA.regions[key];
  view = "past"; picked = null; pickedShip = null;
  K = Math.cos((R.box[0] + R.box[1]) / 2 * Math.PI / 180);
  // where there is no keyless ship feed the map shows other targets, so the words follow what is on it;
  // aircraft are drawn for context only: they move too fast to match to a picture, so nothing counts them
  counted = R.ships.filter((s) => s[6] !== "plane");
  NOUN = counted.every((s) => (s[6] || "ship") === "ship") ? "ship" : "target";
  NOUN_CAP = NOUN[0].toUpperCase() + NOUN.slice(1);
  passes = R.passes.map((p, i) => ({ ...p, i }));
  showWide = !passes.some(sharp); showReach = false;
  clearMap();
  const [lat0, lat1, lon0, lon1] = R.area || R.box;
  drawLand(LAND.world);
  if (key === "baltic" && LAND.baltic) {
    // Mask the coarse coastline only within the bounds of the detailed Baltic inset.
    const [x, y] = proj(68.5, 6);
    el("rect", { x, y, width: 31 * K * S, height: 16.5 * S, fill: "var(--sea)" }, $("g-land"));
    drawLand(LAND.baltic);
  }
  mapLabels(key);
  drawGrid(lat0 - 20, lat1 + 20, lon0 - 30, lon1 + 30, lat1 - lat0 > 8 ? 5 : 2);
  stripNodes = passes.map((p) => el("path", { d: ringPath(p.strip, true), class: `strip ${p.kind} ${p.when}` }, $("g-strips")));
  picNodes = passes.map((p) => (p.pictures || []).map((pic) => el("path", {
    d: ringPath(pic.outline, true), class: `pic${pic.ships ? "" : " empty"}`,
  }, $("g-pics"))));
  shipNodes = R.ships.map((s, i) => dot(s[1], s[2], 3, { class: "ship", "data-i": i }, $("g-ships")));
  for (const b of document.querySelectorAll(".tab")) b.setAttribute("aria-pressed", String(b.dataset.view === view));
  $("list").scrollTop = 0;
  $("tabs").hidden = false;
  $("wide").hidden = !passes.some((p) => p.kind === "wide");
  $("wide").setAttribute("aria-pressed", String(showWide));
  $("reach").hidden = !passes.some((p) => p.kind === "reach");
  $("reach").setAttribute("aria-pressed", "false");
  $("planes").hidden = !R.ships.some((s) => s[6] === "plane");
  regionText();
  fitRegion();
  const recent = passes.slice().reverse().find(p => p.when === "past" && listed(p) && p.status === "imaged");
  pickPass(recent?.i ?? null);
  showInList();
}

function fitRegion() {
  const a = R.area;  // regions without a ship feed: show the whole region, not just its few targets
  zoomTo(R.ships.map((s) => [s[1], s[2]]).concat(a ? [[a[0], a[2]], [a[1], a[3]]] : []), 0.05);
}

function shipPos(s) {  // where to draw a ship: at picture time for the picked past pass, when the log knows it
  const at = picked !== null && passes[picked].when === "past" && extras(s).at;
  return (at && at[picked]) || [s[1], s[2]];
}

function drawRegion() {
  const sel = picked === null ? null : passes[picked];
  passes.forEach((p, i) => {
    const show = p.when === view;
    // past view: the real outlines tell the story, so a past strip appears only for the picked pass
    stripNodes[i].style.display = show && (i === picked || (sel === null && view === "next" && listed(p))) ? "" : "none";
    stripNodes[i].classList.toggle("on", i === picked);
    picNodes[i].forEach((node) => {
      // wide-view outlines are thousands of km across, so they appear only for their own pass
      node.style.display = view === "past" && show && (sel === null ? p.kind !== "wide" : i === picked) ? "" : "none";
      node.classList.toggle("on", i === picked);
    });
  });
  R.ships.forEach((s, i) => {
    const [, , , , inPic, inStrip] = s;
    const viewStrips = inStrip.filter((n) => passes[n].when === view && listed(passes[n]));
    let cls = `ship ${s[6] || "ship"}`;
    if (s[6] === "plane") { /* never counted: no state colour */ }
    else if (sel) {
      if (sel.when === "past" && inPic.includes(picked)) cls += " in-pic";
      else if (inStrip.includes(picked)) cls += " in-strip";
      else cls += " dim";
      if (silentFor(s, picked)) cls += " silent";
    } else {
      if (view === "past" && inPic.some((n) => sharp(passes[n]))) cls += " in-pic";
      else if (viewStrips.length) cls += " in-strip";
      if (view === "past" && isSilent(s)) cls += " silent";
    }
    if (i === pickedShip) cls += " picked";
    shipNodes[i].setAttribute("class", cls);
    shipNodes[i].style.display = s[6] === "plane" && !showPlanes ? "none" : "";
    moveDot(shipNodes[i], ...shipPos(s));
  });
  const trail = $("g-trail");
  trail.replaceChildren();
  const track = pickedShip !== null && extras(R.ships[pickedShip]).track;
  if (track && track.length > 1) {
    el("path", { d: ringPath(track.map((p) => [p[1], p[2]]), true).slice(0, -1), class: "trail" }, trail);
  }
  renderList();
  renderLegend();
  const ship = pickedShip === null ? null : R.ships[pickedShip];
  let result = "";
  if (ship) {
    const next = ship[5].map(n => passes[n]).find(p => p.when === "next" && listed(p));
    result = ship[6] === "plane" ? "Aircraft shown for context only" :
      `${ship[4].length} picture${ship[4].length === 1 ? "" : "s"} in ${R.past_hours} h` +
      (next ? ` · Next pass ${when(next.t)} UTC` : "");
  } else if (sel) {
    result = sel.status === "imaged" ? ships(sel.in_picture) + " in pictures" : passResult(sel);
  }
  selection(sel, ship ? label(ship) : "", result, sel?.pictures?.length ? "Picture details" : "View details");
}

// All views use the same selectable rows and summary panel.
function icon(parent, name) {
  const node = el("svg", {class: "icon " + name, "aria-hidden": "true"}, parent);
  el("use", {href: "#i-" + name}, node);
}
function prettyName(name) {
  // the catalogues write names in capitals; show them the way the missions do (ICEYE and NOAA stay capitals)
  return name.replace(/^SENTINEL-/, "Sentinel-").replace(/^LANDSAT /, "Landsat ").replace(/^AQUA$/, "Aqua")
    .replace(/^CAPELLA-/, "Capella-").replace(/^UMBRA-/, "Umbra-");
}
function passResult(p) {
  if (p.status === "imaged" || p.status === "missed")
    return `${p.in_picture} of ${ships(p.in_strip)} in pictures`;
  return `${ships(p.in_strip)} in strip · ${statusText()[p.status]}`;
}
function selection(p, name, message, action) {
  $("selection").hidden = $("clear").hidden = !p && !name;
  const title = $("selection-title");
  title.replaceChildren();
  if (p?.kind) icon(title, p.kind);
  h("strong", {}, title, p ? prettyName(p.sat) : name);
  if (p?.t) h("span", {}, title, when(p.t) + " UTC");
  $("result").textContent = message;
  $("sensor").textContent = p?.status === "imaged" ?
    [KIND_NAME[p.kind], p.mode && p.mode !== "-" ? p.mode + " mode" : "", p.pictures.length + (p.pictures.length === 1 ? " image" : " images")].filter(Boolean).join(" · ") : "";
  $("result").classList.toggle("confirmed", p?.status === "imaged");
  const button = $("inspect");
  button.replaceChildren();
  if (p?.pictures?.length) icon(button, "image");
  h("span", {}, button, action);
  icon(button, "right");
  $("details-h").textContent = p?.t ? "Pass details" : "Map details";
}
function startList(items, noun, empty) {
  const list = $("list");
  const focused = list.contains(document.activeElement);
  if (focused) {
    const oldIndex = document.activeElement.dataset.index;
    queueMicrotask(() => {
      const buttons = Array.from(list.querySelectorAll("button"));
      const target = buttons.find(b => b.getAttribute("aria-pressed") === "true") ||
        buttons.find(b => b.dataset.index === oldIndex) || buttons[0];
      if (target) target.focus({preventScroll:true});
    });
  }
  list.replaceChildren();
  shownList = items;
  $("list-count").textContent = items.length;
  $("list-count").setAttribute("aria-label", items.length + " " + noun);
  if (!items.length) h("li", {class: "empty-list"}, list, empty);
}
function listRow(p, active, summary, choose, confirmed = false) {
  const list = $("list");
  if (p.t) {
    const date = when(p.t).slice(0, -6);
    if (list.lastElementChild?.dataset.date !== date) {
      const day = h("li", {class: "day"}, list, date);
      h("span", {}, day, "UTC");
    }
  }
  const li = h("li", {"data-date": p.t ? when(p.t).slice(0, -6) : ""}, list);
  const b = h("button", {type: "button", class: "pass", "aria-pressed": String(!!active)}, li);
  b.dataset.index = p.i;
  icon(b, p.kind);
  const name = h("span", {class: "sat-name"}, b, prettyName(p.sat));
  h("span", {class: "sr"}, name, " · " + KIND_NAME[p.kind] + (p.mode && p.mode !== "-" ? " " + p.mode : ""));
  if (p.t) {
    h("span", {class: "sr"}, b, when(p.t).slice(0, -6) + " UTC");
    h("span", {class: "time"}, b, when(p.t).slice(-5));
  }
  const meta = h("span", {class: "meta" + (confirmed ? " confirmed" : "")}, b, summary);
  b.title = KIND_NAME[p.kind] + (p.mode && p.mode !== "-" ? " · " + p.mode : "");
  icon(b, "right");
  b.addEventListener("click", () => { choose(); revealMap(); });
  return meta;
}
function renderList() {
  const items = passes.filter(p => p.when === view && listed(p));
  if (view === "past") items.reverse();
  startList(items, "passes", `No passes cover these ${NOUN}s in this window.`);
  $("hint").textContent = view === "past"
    ? `Choose a pass to see which ${NOUN}s were in a free satellite picture, or select a dot on the map.`
    : `Choose a pass to see where the satellite could take a picture. Plans can change.`;
  for (const p of items) listRow(p, p.i === picked, passResult(p), () => {
    if (p.i === picked) $("inspect").click(); else pickPass(p.i);
  }, p.status === "imaged");
}
function revealMap() {
  if (matchMedia("(max-width: 760px)").matches) window.scrollTo(0, 0);
}
function showInList() {  // keep the picked pass visible by scrolling the list only, never the page
  const btn = $("list").querySelector('[aria-pressed="true"]');
  if (!btn) return;
  const r = btn.getBoundingClientRect(), l = $("list").getBoundingClientRect();
  if (r.top < l.top || r.bottom > l.bottom) $("list").scrollTop += r.top - l.top - (l.height - r.height) / 2;
}
function legendItems(items) {
  const legend = $("legend");
  legend.replaceChildren();
  for (const [shape, colour, text] of items) {
    const li = h("li", {}, legend);
    const sw = h("span", { class: "sw " + shape, "aria-hidden": "true" }, li);
    sw.style.color = colour;
    h("span", {}, li, text);
  }
}
function renderLegend() {
  const past = view === "past", sel = passes[picked];
  const items = [];
  if (past) items.push(["dot", "var(--imaged)", "In picture"]);
  items.push(["dot", "var(--in-strip)", past ? "Strip only" : "In strip"],
             ["dot", "var(--outside)", "Outside"]);
  if (past && (!sel || sel.pictures?.length)) items.push(["box", "var(--imaged)", "Picture outline"]);
  for (const kind of Object.keys(KIND_NAME)) {
    if (sel ? sel.kind !== kind : past || !passes.some(p => p.when === view && listed(p) && p.kind === kind)) continue;
    items.push([kind === "reach" ? "dotted" : past ? "dashed" : "line-key", "var(--" + kind + ")",
                kind === "reach" ? "Commercial reach" : KIND_NAME[kind] + " strip"]);
  }
  if (past && R.ships.some(s => sel ? silentFor(s, picked) : isSilent(s))) items.push(["ring", "var(--warning)", "AIS silence 2 h+"]);
  if (R.ships.some(s => s[6] === "buoy")) items.push(["ring", "var(--buoy)", "NOAA station"]);
  if (showPlanes && R.ships.some(s => s[6] === "plane")) items.push(["ring", "var(--plane)", "Aircraft"]);
  legendItems(items);
}

function linkRow(parent, pic) {
  const row = h("p", { class: "links" }, parent);
  const link = safeUrl(pic.link);
  if (link) h("a", { href: link, target: "_blank", rel: "noopener" }, row,
    link.includes("usgs.gov") ? "USGS record" : link.includes("worldview.earthdata.nasa.gov") ? "Open in NASA Worldview" : "Open in Copernicus Browser");
}

function quicklook(box, p, pics) {
  const shots = pics.filter((x) => safeUrl(x.quicklook));
  if (!shots.length) return;
  const best = shots[0];
  const b = h("button", { type: "button", class: "ql", "aria-label": `Open the quicklook of ${best.name} large` }, box);
  const img = h("img", { src: best.quicklook, alt: `Quicklook of ${best.name}`, loading: "lazy", width: "343", height: "343" }, b);
  const cap = h("span", {}, b, `${best.name.replace(/\.SAFE$/, "")}: ${ships(best.ships)} inside. Rough preview, not map-aligned`
    + (shots.length > 1 ? `; click to step through all ${shots.length}.` : "; click to enlarge."));
  img.addEventListener("error", () => { img.remove(); cap.textContent = "Preview unavailable offline. Connect to the internet to view the original image."; });
  b.addEventListener("click", () => openViewer(p, shots, 0));
}

function pickPass(i) {
  picked = i; pickedShip = null;
  const box = $("detail");
  box.replaceChildren();
  if (i === null) {
    h("p", { class: "muted" }, box, `Pick a pass from the list, or click a ${NOUN} on the map.`);
    drawRegion();
    return;
  }
  const p = passes[i];
  h("h3", {}, box, `${prettyName(p.sat)} · ${when(p.t)} UTC`);
  h("p", { class: "muted" }, box, `${KIND_NAME[p.kind]} pass, ${ago(p.t)}.`);
  if (p.kind === "wide") h("p", { class: "muted" }, box, "MODIS and VIIRS pixels are 375 m to 1 km wide, so they show clouds, "
    + "ice, smoke and big slicks rather than single ships. They see heat at night too.");
  h("p", {}, box, STATUS_LONG()[p.status]);
  if (p.when === "next" && R.ahead) h("p", { class: "muted" }, box,
    "Moving ships are counted where their course and speed take them (up to 3 h ahead), but drawn where they are now.");
  const dl = h("dl", { class: "num" }, box);
  const row = (k, v) => { h("dt", {}, dl, k); h("dd", {}, dl, v); };
  row(`${NOUN_CAP}s in strip`, String(p.in_strip));
  if (p.when === "past") row("Inside a picture", p.status === "imaged" || p.status === "missed" ? String(p.in_picture) : "-");
  if (p.planned !== undefined) row("Inside ESA's plan", String(p.planned));
  if (p.mode && p.mode !== "-") row("Radar mode", p.mode === "IW" ? "IW (250 km wide)" : p.mode === "EW" ? "EW (400 km wide, sea ice)" : p.mode);
  if (p.dark) row("Too dark", `${ships(p.dark)} (camera needs sun)`);
  if (p.when === "past") {
    const inStrip = R.ships.filter((s) => s[5].includes(i));
    const replayed = inStrip.filter((s) => extras(s).at && extras(s).at[i]).length;
    if (replayed) row("Positions used", `${replayed} interpolated track, ${inStrip.length - replayed} latest position`);
    const quiet = R.ships.filter((s) => silentFor(s, i)).length;
    if (quiet) row("AIS silent", `${ships(quiet)} (ringed)`);
  }
  const pics = (p.pictures || []).slice().sort((a, b) => b.ships - a.ships);
  if (pics.length) {
    quicklook(box, p, pics);
    linkRow(box, pics[0]);
    if (pics.length > 1) h("p", { class: "muted" }, box, `${pics.length} picture pieces on this pass (outlined on the map).`);
  }
  if (p.when === "past" && pics.length && p.kind !== "wide") {
    zoomTo(pics.flatMap(x => x.outline));
  } else {
    // Allow space for the legend and enough coast to recognise the pass.
    zoomTo(R.ships.filter(s => s[5].includes(i)).map(shipPos), 0.32, 250);
  }
  drawRegion();
}

function pickShip(i) {
  picked = null; pickedShip = i;
  const s = R.ships[i], box = $("detail");
  box.replaceChildren();
  h("h3", {}, box, label(s));
  if (s[7] && s[6] !== "plane") h("p", {}, box, s[7]);
  h("p", { class: "muted num" }, box, `${s[1].toFixed(3)}, ${s[2].toFixed(3)}${s[6] === "buoy" || s[6] === "point" ? "" : ` · speed ${s[3] === null ? "unknown" : s[3] + " kn"}`}`);
  if (s[6] === "plane") {
    h("p", {}, box, "Live position when the map was built (adsb.lol). Aircraft fly about 15 km a minute, so they "
      + "are shown for context and never matched to a picture.");
    drawRegion();
    return;
  }
  const x = extras(s);
  if (x.track && x.track.length > 1) h("p", { class: "muted" }, box, `Dashed line: its logged track over the last ${duration(x.track[0][0] * 60000)}.`);
  else if (s[3] !== null && s[3] > 1) h("p", {}, box, "This one is moving and the ship log has no track for it, so past passes use its latest position.");
  for (const [t0, t1, covered] of x.gaps || []) {
    const end = t1 ? `${when(t1)} UTC (${duration(new Date(t1) - new Date(t0))})` : "still silent at the last check";
    h("p", { class: "warn num" }, box, `AIS silence: no position from ${when(t0)} UTC to ${end}, while ${covered.map((n) =>
      `${prettyName(passes[n].sat)} took a radar picture at ${when(passes[n].t)}`).join(" and ")}.`);
  }
  if (x.gaps && x.gaps.length) h("p", { class: "muted" }, box, "Possible reasons: out of receiver range, a broken or "
    + "switched-off transmitter. Open the radar picture and look near its last known spot.");
  const pics = s[4].map((n) => passes[n]);
  h("p", {}, box, pics.length ? `Inside ${pics.length} real picture${pics.length > 1 ? "s" : ""} in the last ${R.past_hours} h:`
    : `Not inside any real picture in the last ${R.past_hours} h.`);
  for (const p of pics) {
    const used = x.at && x.at[p.i] ? "interpolated track" : "latest position";
    h("p", { class: "num" }, box, `${prettyName(p.sat)} · ${when(p.t)} UTC${p.mode && p.mode !== "-" ? " · " + p.mode : ""} · ${used}`);
    const holder = (p.pictures || []).filter((y) => y.ships).sort((a, b) => b.ships - a.ships)[0];
    if (holder) linkRow(box, holder);
  }
  const next = s[5].map((n) => passes[n]).filter((p) => p.when === "next" && listed(p));
  if (next.length) h("p", { class: "muted num" }, box, `Next strip over it: ${prettyName(next[0].sat)}, ${when(next[0].t)} UTC.`);
  drawRegion();
}

function regionText() {
  const pastAll = passes.filter((p) => p.when === "past"), nextAll = passes.filter((p) => p.when === "next");
  const past = pastAll.filter(sharp);
  const inPic = counted.filter((s) => s[4].some((n) => sharp(passes[n]))).length;
  const imaged = past.filter((p) => p.status === "imaged").length;
  const wideImaged = pastAll.filter((p) => p.kind === "wide" && p.status === "imaged").length;
  const replayed = counted.filter((s) => extras(s).at && Object.keys(extras(s).at).length).length;
  const silent = counted.filter(isSilent).length;
  const next = nextAll.filter(sharp).length ? nextAll.filter(sharp) : nextAll.filter((p) => p.kind === "wide");
  $("scope").textContent = R.region;
  document.title = `OrbitalShadow: ${R.region}`;
  $("title").textContent = "Satellite passes";
  $("map-label").textContent = `Map of ${R.region} with ${NOUN}s, satellite picture strips and real picture outlines`;
  $("past-h").textContent = R.past_hours; $("next-h").textContent = R.next_hours;
  fitLabel(`Fit ${NOUN}s`);
  const planes = R.ships.length - counted.length;
  $("overview-label").textContent = "Region summary";
  $("overview-result").textContent = `${inPic} of ${ships(counted.length)} in pictures · ${R.past_hours} h`;
  $("built").textContent = `Built ${R.built} · ${ships(counted.length)}${planes ? ` · ${planes} aircraft` : ""}`;
  kpi(1, `${NOUN_CAP}s on the map`, String(counted.length), replayed ? `${replayed} with a logged track` : "");
  kpi(2, "Inside a real picture", String(inPic), `in the last ${R.past_hours} h`);
  kpi(3, "Passes with a picture", `${imaged} of ${past.length}`, `${past.filter((p) => p.status === "pending").length} not published yet`);
  kpi(4, "Next pass", next.length ? `${when(next[0].t)} UTC` : "none in window", next.length ? `${prettyName(next[0].sat)}, ${ships(next[0].in_strip)}` : "");
  $("finding").textContent = `In the last ${R.past_hours} h, ${inPic} of ${ships(counted.length)} sat inside a real `
    + `satellite picture, on ${imaged} of ${past.length} passes. `
    + (wideImaged ? `NASA's wide-view satellites (MODIS, VIIRS) covered the area on ${wideImaged} more. ` : "")
    + (silent ? `${ships(silent)} went quiet (no AIS) for 2 h or more while a Sentinel-1 radar picture covered them. ` : "")
    + (next.length ? `Next: ${prettyName(next[0].sat)} at ${when(next[0].t)} UTC over ${ships(next[0].in_strip)}.` : "");
  $("foot-how").textContent = "Strips are where each satellite can look; green outlines are pictures really taken (from the "
    + `ESA, USGS and NASA catalogues), and a ${NOUN} counts only if it sits inside one. `
    + (R.ships.some((s) => extras(s).at) ? "Ships with a logged track (data/ships.jsonl) are checked where they were "
      + "when each satellite flew over (interpolated track); the rest at their latest position." : "Past passes use each target's latest "
      + "position: reliable for anchored ships and fixed points, rough for moving ones.");
  const stale = !DATA.notice && Date.now() - new Date(DATA.now) > 2 * 3600 * 1000;
  $("notice").textContent = DATA.notice || (stale ? `Built ${R.built}: positions and upcoming passes are out of date. `
    + "Rebuild with python -m orbital_shadow.webmap" : "");
  $("notice").hidden = !DATA.notice && !stale;
}

function kpi(n, title, value, sub) {
  $(`k${n}-t`).textContent = title;
  $(`k${n}`).replaceChildren(document.createTextNode(value));
  if (sub) h("span", { class: "sub" }, $(`k${n}`), sub);
}

function regionTick(now) {
  // strips of satellites overhead right now pulse (the clock runs on: a map built an hour ago still knows)
  const live = (p) => Math.abs(new Date(p.t) - now) <= 300000;
  passes.forEach((p, i) => stripNodes[i].classList.toggle("overhead", p.when === "next" && live(p)));
  const coming = passes.filter((p) => p.when === "next" && sharp(p) && new Date(p.t) > now - 300000);
  const p = coming[0];
  return p ? [live(p) ? `${prettyName(p.sat)} overhead now` : `Next pass: ${prettyName(p.sat)} in ${countdown(new Date(p.t) - now)}`, live(p)]
    : ["No more passes in this window", false];
}

function fitLabel(text) {
  $("zfit").title = text;
  $("zfit").setAttribute("aria-label", text);
}

// Quiet geographic context for the regional charts. Labels are presentation only.
// They use the same projection as the coastline, with type held at screen size.
const chartLabels = {
  baltic: [["Sweden",62.5,15.5],["Finland",63.5,26.4],["Estonia",58.65,25.7],["Latvia",56.85,26],
    ["Lithuania",55.35,23.7],["Norway",61.9,9.5],["Baltic Sea",56.75,19.3,true]],
  "tampa-gulf": [["Florida",28.95,-81.6],["Gulf of Mexico",26.3,-85.8,true]],
  "english-channel": [["England",51.4,-2],["France",48.7,1.5],["English Channel",50,-2.8,true]],
  "strait-of-hormuz": [["Iran",27.9,56.7],["Oman",24,56.6],["Gulf of Oman",24.8,59,true]],
  panama: [["Panama",8.55,-80.6],["Caribbean Sea",10.3,-79.4,true],["Gulf of Panama",7.9,-79.1,true]],
  "south-china-sea": [["Vietnam",14.7,108],["South China Sea",13,114,true]]
};
function mapLabels(key) {
  for (const [name, lat, lon, water] of chartLabels[key] || []) {
    const [x,y] = proj(lat,lon);
    el("text", {x,y,class:water ? "water-name" : "land-name"}, $("g-labels"), water ? name : name.toUpperCase());
  }
}
function positionLabels(px) {
  const labels = $("g-labels");
  const width = Math.min(1, svg.clientWidth / 600);
  labels.setAttribute("font-size", px * Math.max(10, width * 13));
  labels.style.display = px > 4 || px < 0.25 ? "none" : "";
}
