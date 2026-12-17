// ---- world view: every satellite's ground track and live strip, plus passes predicted over any point ----
// The tracks were worked out in Python when the page was built (one point a minute, an hour back to a day
// ahead), so this only interpolates between them: no orbit maths in the browser.
const RAD = Math.PI / 180, EARTH = 6371;
const W = DATA.world, T0 = Date.parse(W.t0), STEP = W.step * 1000, TEND = T0 + (W.sats[0].track.length - 1) * STEP;
const unitv = (lat, lon) => [Math.cos(lat * RAD) * Math.cos(lon * RAD), Math.cos(lat * RAD) * Math.sin(lon * RAD), Math.sin(lat * RAD)];
const dotv = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const crossv = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const norm = (a) => { const n = Math.hypot(...a); return a.map((x) => x / n); };
const angle = (a, b) => Math.acos(Math.max(-1, Math.min(1, dotv(a, b))));
const latlon = (u) => [Math.asin(u[2]) / RAD, Math.atan2(u[1], u[0]) / RAD];
const units = W.sats.map((s) => s.track.map((p) => unitv(p[0], p[1])));
let point = null, predictions = [], wpicked = null, wNodes = [];  // wpicked: {sat: i} or {pass: i}

function sunElevation(lat, lon, ms) {  // same low-precision formula as geo.py, about half a degree
  const d = (ms - Date.UTC(2000, 0, 1, 12)) / 86400000;
  const g = (357.529 + 0.98560028 * d) * RAD;
  const ecl = (280.459 + 0.98564736 * d + 1.915 * Math.sin(g) + 0.020 * Math.sin(2 * g)) * RAD;
  const tilt = (23.439 - 0.00000036 * d) * RAD;
  const ra = Math.atan2(Math.cos(tilt) * Math.sin(ecl), Math.cos(ecl)), dec = Math.asin(Math.sin(tilt) * Math.sin(ecl));
  const ha = ((280.46061837 + 360.98564736629 * d) % 360 + lon) * RAD - ra;
  return Math.asin(Math.sin(lat * RAD) * Math.sin(dec) + Math.cos(lat * RAD) * Math.cos(dec) * Math.cos(ha)) / RAD;
}
function bearing(lat1, lon1, lat2, lon2) {
  const a = lat1 * RAD, b = lat2 * RAD, dl = (lon2 - lon1) * RAD;
  return Math.atan2(Math.sin(dl) * Math.cos(b), Math.cos(a) * Math.sin(b) - Math.sin(a) * Math.cos(b) * Math.cos(dl)) / RAD;
}
function destination(lat, lon, brg, km) {
  const la = lat * RAD, d = km / EARTH, b = brg * RAD;
  const la2 = Math.asin(Math.sin(la) * Math.cos(d) + Math.cos(la) * Math.sin(d) * Math.cos(b));
  const lo2 = lon * RAD + Math.atan2(Math.sin(b) * Math.sin(d) * Math.cos(la), Math.cos(d) - Math.sin(la) * Math.sin(la2));
  return [la2 / RAD, ((lo2 / RAD) + 540) % 360 - 180];
}
function subAt(si, ms) {  // the point under satellite si at time ms, or null outside the saved tracks
  const f = (ms - T0) / STEP, i = Math.floor(f);
  if (i < 0 || i >= units[si].length - 1) return null;
  const a = units[si][i], b = units[si][i + 1], w = f - i;
  return latlon(norm([0, 1, 2].map((k) => a[k] * (1 - w) + b[k] * w)));
}
function unwrap(points) {  // keep longitudes continuous, so a strip across the date line isn't drawn around the world
  let prev = null;
  return points.map(([lat, lon]) => {
    if (prev !== null) while (lon - prev > 180) lon -= 360;
    if (prev !== null) while (prev - lon > 180) lon += 360;
    prev = lon;
    return [lat, lon];
  });
}
function swath(si, ms, halfS) {  // outline of what satellite si can see from ms - halfS to ms + halfS, like webmap.strip
  const sat = W.sats[si], track = [];
  for (let s = -halfS; s <= halfS; s += 20) { const p = subAt(si, ms + s * 1000); if (p) track.push(p); }
  if (track.length < 2) return null;
  const near = sat.side === "both" ? -sat.far : sat.near, a = [], b = [];
  track.forEach(([lat, lon], i) => {
    const before = track[Math.max(i - 1, 0)], after = track[Math.min(i + 1, track.length - 1)];
    const right = bearing(...before, ...after) + 90;
    a.push(destination(lat, lon, right, near)); b.push(destination(lat, lon, right, sat.far));
  });
  return unwrap(a.concat(b.reverse()));
}
function wrapPath(ring) {  // a strip across the date line is drawn again on the other edge of the map
  const lons = ring.map((p) => p[1]), shift = Math.min(...lons) < -180 ? 360 : Math.max(...lons) > 180 ? -360 : 0;
  return ringPath(ring, true) + (shift ? ringPath(ring.map(([lat, lon]) => [lat, lon + shift]), true) : "");
}
function trackPath(si, ms) {  // one orbit (about 100 min) of ground track from 10 min ago, split at the date line
  let d = "", prev = null;
  for (let s = -600; s <= 6000; s += 60) {
    const p = subAt(si, ms + s * 1000);
    if (!p) { prev = null; continue; }
    const [x, y] = proj(...p);
    d += `${prev === null || Math.abs(p[1] - prev) > 180 ? "M" : "L"}${x.toFixed(0)} ${y.toFixed(0)}`;
    prev = p[1];
  }
  return d;
}
const canSee = (si, ms) => {  // cameras need daylight under them; radar and night-capable wide view always can
  const sat = W.sats[si], p = subAt(si, ms);
  return p !== null && (sat.min_sun <= -90 || sunElevation(p[0], p[1], ms) >= sat.min_sun);
};

function predict(lat, lon, fromMs) {
  const v = unitv(lat, lon), out = [], step = W.step;
  W.sats.forEach((sat, si) => {
    const U = units[si], reach = (sat.far + 450) / EARTH, ang = U.map((u) => angle(u, v));
    for (let i = 1; i < U.length - 1; i++) {
      if (ang[i] > reach || ang[i] > ang[i - 1] || ang[i] >= ang[i + 1]) continue;  // >=: a flat minimum counts once
      let best = null;
      for (let s = -step; s <= step; s += 1) {  // refine to the second around the closest minute
        const [a, b, w] = s < 0 ? [U[i - 1], U[i], 1 + s / step] : [U[i], U[i + 1], s / step];
        const u = norm([0, 1, 2].map((k) => a[k] * (1 - w) + b[k] * w)), d = angle(u, v);
        if (!best || d < best.d) best = { d, s, u };
      }
      const t = T0 + (i * step + best.s) * 1000;
      if (t < fromMs - 600000) continue;
      const onRight = dotv(crossv(norm(U[i + 1].map((x, k) => x - U[i - 1][k])), best.u), v) > 0;
      const km = best.d * EARTH;
      const covers = sat.side === "both" ? km <= sat.far : onRight === (sat.side === "right") && km >= sat.near && km <= sat.far;
      if (!covers) continue;
      out.push({ si, sat: sat.name, kind: sat.kind, t, km: Math.round(km), right: onRight,
                 dark: sat.min_sun > -90 && sunElevation(lat, lon, t) < sat.min_sun });
    }
  });
  return out.sort((a, b) => a.t - b.t);
}

function showWorld(target = null) {
  mode = "world"; point = target; wpicked = null; K = 1;
  clearMap();
  drawLand(LAND.world);
  drawGrid(-90, 90, -180, 180, 30);
  wNodes = W.sats.map((sat, si) => ({
    track: el("path", { class: `track ${sat.kind}` }, $("g-strips")),
    swath: el("path", { class: `swath ${sat.kind}` }, $("g-strips")),
    dot: dot(0, 0, 4, { class: "sat", "data-s": si }, $("g-ships")),
  }));
  if (point) {
    dot(point.lat, point.lon, 7, { class: "point" }, $("g-trail"));
    predictions = predict(point.lat, point.lon, clock());
  } else predictions = [];
  $("list").scrollTop = 0;
  $("tabs").hidden = true; $("wide").hidden = true; $("reach").hidden = true; $("planes").hidden = true;
  fitLabel(point ? "Fit area" : "Whole world");
  worldText();
  fitWorld();
  worldTick(clock());
  pickWorld(null);
}

function fitWorld() {
  if (!point) { zoomTo([[-62, -180], [80, 180]], 0); return; }
  const b = point.box || [point.lat - 12, point.lat + 12, point.lon - 16, point.lon + 16];
  zoomTo([[b[0], b[2]], [b[1], b[3]]], 0.4);
}

function worldTick(now) {
  W.sats.forEach((sat, si) => {
    const n = wNodes[si], p = subAt(si, now);
    n.dot.style.display = p ? "" : "none";
    if (!p) { n.swath.removeAttribute("d"); n.track.removeAttribute("d"); return; }
    moveDot(n.dot, ...p);
    n.track.setAttribute("d", trackPath(si, now));
    const ring = swath(si, now, 240);
    n.swath.setAttribute("d", ring ? wrapPath(ring) : "");
    const sees = canSee(si, now);
    n.swath.setAttribute("class", `swath ${sat.kind}${sees ? " active" : " dark"}`);
  });
  if (now > TEND) return ["Saved tracks have run out: rebuild the map", false];
  const next = predictions.filter((p) => !p.dark && p.t > now - 300000)[0];
  if (point && next) {
    const live = Math.abs(next.t - now) <= 300000;
    return [live ? `${prettyName(next.sat)} overhead now` : `Next pass: ${prettyName(next.sat)} in ${countdown(next.t - now)}`, live];
  }
  return [`${W.sats.filter((_, si) => canSee(si, now)).length} of ${W.sats.length} satellites can see the ground now`, false];
}

function worldText() {
  const title = point ? point.title : "Whole world";
  const seen = predictions.filter((p) => !p.dark), now = clock();
  $("scope").textContent = title;
  document.title = `OrbitalShadow: ${title}`;
  $("title").textContent = point ? "Predicted passes" : "Satellites in orbit";
  $("hint").textContent = point ? `Choose a pass over ${title}. Predictions show possible coverage only.`
    : "Choose a satellite to follow its path, or enter coordinates for pass predictions.";
  $("overview-label").textContent = point ? "Point summary" : "World summary";
  $("overview-result").textContent = point ? `${seen.length} predicted passes · 24 h` : `${W.sats.length} satellites tracked`;
  $("map-label").textContent = `World map with the ground tracks and live picture strips of ${W.sats.length} free imaging satellites`;
  $("built").textContent = `Orbits from ${DATA.built}`;
  kpi(1, "Satellites tracked", String(W.sats.length), "Sentinel-1, Sentinel-2, Landsat, MODIS, VIIRS");
  kpi(2, "Can see the ground now", String(W.sats.filter((_, si) => canSee(si, now)).length), "cameras need daylight");
  if (point) {
    kpi(3, "Predicted passes", String(seen.length), `next 24 h${predictions.length > seen.length ? `, ${predictions.length - seen.length} more in the dark` : ""}`);
    kpi(4, "Next pass", seen.length ? `${when(seen[0].t)} UTC` : "none in window", seen.length ? prettyName(seen[0].sat) : "");
  } else {
    kpi(3, "Tracks saved until", `${when(TEND)} UTC`, "rebuild the map for more");
    kpi(4, "Next pass", "pick a point", "a region above, or lat, lon");
  }
  const cmd = point && (point.key ? `python -m orbital_shadow.webmap --region ${point.key}`
    : `python -m orbital_shadow.report --lat ${point.lat} --lon ${point.lon} --past`);
  $("finding").textContent = point
    ? `${seen.length} passes over ${title} in the next 24 h, predicted from orbits${seen.length ? `; next: ${prettyName(seen[0].sat)} at ${when(seen[0].t)} UTC` : ""}. `
      + `These are not checked against the picture catalogues: for real pictures, run ${cmd}.`
    : `Positions of ${W.sats.length} free imaging satellites. Each solid band is the strip a satellite can see right now; `
      + "dashed bands are cameras over the night side. Pick a region above, or type a latitude and longitude.";
  $("foot-how").textContent = "World view: ground tracks worked out from CelesTrak orbits when the page was built, moved by "
    + "your clock. Predicted passes are where a satellite can look, not proof that it took a picture.";
  $("notice").textContent = DATA.notice || "";
  $("notice").hidden = !DATA.notice;
}

function drawWorld() {
  W.sats.forEach((_, si) => {
    const on = wpicked && ((wpicked.sat === si) || (wpicked.pass !== undefined && predictions[wpicked.pass].si === si));
    wNodes[si].track.classList.toggle("on", !!on);
    wNodes[si].dot.classList.toggle("on", !!on);
  });
  $("g-pics").replaceChildren();
  if (wpicked && wpicked.pass !== undefined) {
    const p = predictions[wpicked.pass], ring = swath(p.si, p.t, 360);
    if (ring) el("path", { d: wrapPath(ring), class: `strip ${p.kind} on` }, $("g-pics"));
  }
  renderWorldList();
  legendItems([["line-key", "var(--radar)", "Radar"], ["line-key", "var(--optical)", "Camera"],
    ["line-key", "var(--wide)", "Wide view"], ["dot", "var(--text)", "Satellite"],
    ["dashed", "var(--muted)", "Night side"], ["ring", "var(--warning)", "Your point"]].slice(0, point ? 6 : 5));
  const pass = predictions[wpicked?.pass], sat = W.sats[wpicked?.sat];
  selection(pass || (sat && {sat:sat.name, kind:sat.kind}), "", pass ?
    (pass.dark ? "Too dark for this camera" : `Predicted pass · ${pass.km} km from track`) :
    sat ? KIND_NAME[sat.kind] + " · " + (canSee(wpicked.sat, clock()) ? "Can see the ground" : "Out of view") : "", "View details");
}

function renderWorldList() {
  const items = point ? predictions.map((p,i) => ({...p,i})) : W.sats.map((s,i) => ({sat:s.name, kind:s.kind, i}));
  startList(items, point ? "predicted passes" : "satellites", "No passes over this point in the saved tracks.");
  const now = clock();
  for (const p of items) {
    const on = point ? wpicked?.pass === p.i : wpicked?.sat === p.i;
    const at = !point && subAt(p.i, now);
    const summary = point ?
      `${p.dark ? "Too dark" : "Predicted"} · ${p.km} km ${p.km < 5 ? "below" : p.right ? "right" : "left"} of track`
      : at ? `${canSee(p.i, now) ? "Can see" : "Night side"} · ${at[0].toFixed(1)}, ${at[1].toFixed(1)}` : "Outside saved tracks";
    listRow(p, on, summary, () => {
      if (on) $("inspect").click(); else pickWorld(point ? {pass:p.i} : {sat:p.i});
    });
  }
}

function pickWorld(sel) {
  wpicked = sel;
  const box = $("detail");
  box.replaceChildren();
  if (sel === null) {
    h("p", { class: "muted" }, box, point ? "Pick a predicted pass to see its strip." : "Pick a satellite, or click one on the map.");
  } else if (sel.sat !== undefined) {
    const sat = W.sats[sel.sat], at = subAt(sel.sat, clock());
    h("h3", {}, box, prettyName(sat.name));
    h("p", { class: "muted" }, box, `${KIND_NAME[sat.kind]}, strip ${sat.side === "both" ? `${2 * sat.far} km wide, centred`
      : `${sat.near}-${sat.far} km to the right of its path`}.`);
    if (at) h("p", { class: "num" }, box, `Now over ${at[0].toFixed(2)}, ${at[1].toFixed(2)}: `
      + (canSee(sel.sat, clock()) ? "it can take a picture here." : "too dark for its camera here."));
    if (at) zoomTo([at], 0, 2400);
  } else {
    const p = predictions[sel.pass];
    h("h3", {}, box, `${prettyName(p.sat)} · ${when(p.t)} UTC`);
    h("p", { class: "muted" }, box, `${KIND_NAME[p.kind]} pass, predicted from its orbit: the point is ${p.km} km `
      + `${p.km < 5 ? "below" : p.right ? "right" : "left"} of its track.`);
    h("p", {}, box, p.dark ? "Too dark: its camera needs the sun higher than this." : "Within its strip. Whether the "
      + "sensor is switched on is not known: the picture catalogues are only checked for bundled regions.");
    const ring = swath(p.si, p.t, 360);
    if (ring) zoomTo(unwrap(ring.concat([[point.lat, point.lon]])), 0.1);  // keep the point on the strip's side of the date line
  }
  drawWorld();
}
