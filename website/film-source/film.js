/* An old cinema at night. The sign and the stage below it never change their place, and
   nothing moves while there is something to read. seek(t) draws any moment. */
export const LEN = 70;
const W = 1920, H = 1080, out = document.getElementById("c").getContext("2d");
await Promise.all(["Bebas", "Shrik", "Barlow"].map(f => document.fonts.load(`60px ${f}`)));
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), mix = (a, b, k) => a + (b - a) * k;
const ss = (a, b, t) => { t = clamp((t - a) / (b - a)); return t * t * (3 - 2 * t); };
const io = t => { t = clamp(t); return t < .5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2; };
const back = t => { t = clamp(t); return 1 + 2.4 * (t - 1) ** 3 + 1.4 * (t - 1) ** 2; };
let seed = 11; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
const INK = "#1b1210", RED = "#c4201d", GOLD = "#f6c65b", PAPER = "#fff2d2", MINT = "#7fe3c0", AMBER = "#ffb02e";
const canvas = (w, h, f) => { const c = document.createElement("canvas"); c.width = w; c.height = h; f(c.getContext("2d"), w, h); return c; };
const box = (g, x, y, w, h, r = 0) => { g.beginPath(); g.roundRect(x, y, w, h, r); };
const line = (g, ...p) => { g.beginPath(); p.forEach(([x, y], i) => i ? g.lineTo(x, y) : g.moveTo(x, y)); g.stroke(); };
const text = (g, s, x, y, font, color, align = "center") => { g.font = font; g.fillStyle = color; g.textAlign = align; g.textBaseline = "alphabetic"; g.fillText(s, x, y); };

// ── places (in pixels of the close view) ─────────────────────────────
const SIGN = { x: 150, y: 74, w: 1620, h: 424 }, STAGE = { x: 190, y: 566, w: 1540, h: 384 }, GROUND = 984;
const X0 = -520, Y0 = -560, WW = 2960, WH = GROUND - Y0;           // the painted world

// ── the building, once without and once with its lights ──────────────
function building(lit) {
  return canvas(WW, WH, (g) => {
    g.translate(-X0, -Y0); seed = 5;
    const sky = g.createLinearGradient(0, Y0, 0, 900); sky.addColorStop(0, "#050914"); sky.addColorStop(1, "#14263a"); g.fillStyle = sky; g.fillRect(X0, Y0, WW, WH);
    for (let i = 0; i < 240; i++) { g.fillStyle = `rgba(220,232,255,${.15 + rnd() * .6})`; const r = rnd() * 1.7 + .5; g.fillRect(X0 + rnd() * WW, Y0 + rnd() * 700, r, r); }
    for (const [x, w, top] of [[-520, 300, 120], [-250, 260, -40], [1910, 230, -10], [2120, 330, 170]]) {
      g.fillStyle = "#0a1220"; g.fillRect(x, top, w, GROUND - top); g.fillStyle = "#070d18"; g.fillRect(x, top - 10, w, 12);
      for (let a = x + 26; a < x + w - 40; a += 52) for (let b = top + 40; b < GROUND - 190; b += 74) { const on = rnd() > .8; g.fillStyle = on ? "rgba(255,205,120,.55)" : "rgba(120,160,200,.07)"; g.fillRect(a, b, 24, 38); }
    }
    // the front: three steps, like the picture palaces of the thirties
    const wall = (x, y, w) => {
      const q = g.createLinearGradient(0, y, 0, GROUND); lit ? (q.addColorStop(0, "#0f3b45"), q.addColorStop(.5, "#125361"), q.addColorStop(1, "#0b3039")) : (q.addColorStop(0, "#071a20"), q.addColorStop(1, "#06151a"));
      g.fillStyle = q; g.fillRect(x, y, w, GROUND - y);
      for (let a = x; a < x + w; a += 34) { g.fillStyle = "rgba(0,0,0,.20)"; g.fillRect(a, y, 5, GROUND - y); g.fillStyle = `rgba(160,235,240,${lit ? .07 : .025})`; g.fillRect(a + 5, y, 3, GROUND - y); }
      g.fillStyle = lit ? "#c99a45" : "#33291a"; g.fillRect(x - 8, y - 14, w + 16, 16); g.fillStyle = lit ? "#7d5a22" : "#1d170f"; g.fillRect(x - 8, y + 2, w + 16, 5);
    };
    wall(-30, 60, 1980); wall(140, -60, 1640); 
    g.fillStyle = lit ? "#0a2229" : "#050f13"; g.fillRect(100, 540, 1720, GROUND - 540);
    // canopy
    const c = g.createLinearGradient(0, 40, 0, 545); lit ? (c.addColorStop(0, "#d3342b"), c.addColorStop(.5, "#a51d19"), c.addColorStop(1, "#6e100f")) : (c.addColorStop(0, "#2a0f10"), c.addColorStop(1, "#160809"));
    g.fillStyle = c; box(g, SIGN.x - 62, SIGN.y - 58, SIGN.w + 124, SIGN.h + 116, 34); g.fill();
    g.strokeStyle = lit ? "#f0c469" : "#3d301b"; g.lineWidth = 5; box(g, SIGN.x - 57, SIGN.y - 53, SIGN.w + 114, SIGN.h + 106, 30); g.stroke(); box(g, SIGN.x - 9, SIGN.y - 9, SIGN.w + 18, SIGN.h + 18, 8); g.stroke();
    // the stage's frame, and lamps shining down beside it
    g.fillStyle = lit ? "#c99a45" : "#2c2316"; box(g, STAGE.x - 16, STAGE.y - 6, STAGE.w + 32, STAGE.h + 30, 6); g.fill(); g.fillStyle = "#0a0608"; g.fillRect(STAGE.x, STAGE.y, STAGE.w, STAGE.h);
    if (lit) for (const x of [135, 1785]) { const q = g.createRadialGradient(x, 560, 0, x, 560, 380); q.addColorStop(0, "rgba(255,214,140,.75)"); q.addColorStop(1, "rgba(255,190,100,0)"); g.fillStyle = q; g.beginPath(); g.moveTo(x - 12, 552); g.lineTo(x + 12, 552); g.lineTo(x + 120, GROUND); g.lineTo(x - 120, GROUND); g.fill(); }
    g.fillStyle = lit ? "#5c4a35" : "#14100c"; g.fillRect(X0, GROUND - 12, WW, 12);
  });
}
const dark = building(false), lit = building(true);
const face = canvas(SIGN.w, SIGN.h, (g, w, h) => {
  g.fillStyle = PAPER; g.fillRect(0, 0, w, h);
  for (const y of [.17, .5, .83]) { const q = g.createLinearGradient(0, h * (y - .17), 0, h * (y + .17)); q.addColorStop(0, "rgba(255,255,255,0)"); q.addColorStop(.5, "rgba(255,255,255,.75)"); q.addColorStop(1, "rgba(255,255,255,0)"); g.fillStyle = q; g.fillRect(0, 0, w, h); }
  const q = g.createRadialGradient(w / 2, h / 2, h * .6, w / 2, h / 2, w * .58); q.addColorStop(0, "rgba(214,140,50,0)"); q.addColorStop(1, "rgba(214,140,50,.42)"); g.fillStyle = q; g.fillRect(0, 0, w, h);
});
const glow = (c, r) => canvas(r * 2, r * 2, g => { const q = g.createRadialGradient(r, r, 0, r, r, r); q.addColorStop(0, c); q.addColorStop(.3, c.replace(/[\d.]+\)$/, ".28)")); q.addColorStop(1, c.replace(/[\d.]+\)$/, "0)")); g.fillStyle = q; g.fillRect(0, 0, r * 2, r * 2); });
const warm = glow("rgba(255,205,110,1)", 40);
const bulbs = []; { const a = SIGN.x - 34, b = SIGN.y - 32, w = SIGN.w + 68, h = SIGN.h + 64, n1 = 40, n2 = 11;
  for (let i = 0; i < n1; i++) bulbs.push([a + w * i / n1, b]); for (let i = 0; i < n2; i++) bulbs.push([a + w, b + h * i / n2]); for (let i = 0; i < n1; i++) bulbs.push([a + w - w * i / n1, b + h]); for (let i = 0; i < n2; i++) bulbs.push([a, b + h - h * i / n2]); }

// ── letters on the sign ──────────────────────────────────────────────
const meter = document.createElement("canvas").getContext("2d");
function row(s, size, y, color = INK, gap = .035) {                // → letters, centred
  meter.font = `${size}px Bebas`; const w = [...s].map(c => c === " " ? size * .24 : meter.measureText(c).width + size * gap), all = w.reduce((a, b) => a + b, 0);
  let x = SIGN.x + SIGN.w / 2 - all / 2; return [...s].map((c, i) => { const o = { c, size, x: x + w[i] / 2, y, color, w: w[i] }; x += w[i]; return o; }).filter(o => o.c !== " ");
}
const mid = SIGN.y + SIGN.h / 2, two = (a, b, sa = 210, sb = 210, ca = INK, cb = INK) => [...row(a, sa, mid - 104, ca), ...row(b, sb, mid + 104, cb)];
function letter(o, x = o.x, y = o.y, size = o.size, rot = 0, sy = 1, lift = 0) {
  g.save(); g.translate(x, y); g.rotate(rot); g.scale(1, sy); g.font = `${size}px Bebas`; g.textAlign = "center"; g.textBaseline = "alphabetic"; const b = size * .35;
  g.fillStyle = "rgba(120,60,10,.26)"; g.fillText(o.c, 5 + lift * 14, b + 6 + lift * 18); g.fillStyle = o.color; g.fillText(o.c, 0, b); g.restore();
}
// a messy name: the junk falls down, the rest moves together
function mess(rows, size, junkAt, moveAt, clean, late) {
  const all = rows.flatMap(([s, y, keep]) => { const L = row(s, size, y); return L.map((o, i) => ({ ...o, keep: keep && keep[[...s].slice(0, 99).map((c, j) => c === " " ? -1 : j).filter(j => j >= 0)[i]] === "1" })); });
  const junk = all.filter(o => !o.keep), kept = all.filter(o => o.keep), goal = clean.filter(o => !late || !late(o)), extra = clean.filter(o => late && late(o));
  if (kept.length !== goal.length) throw Error(`${kept.map(o => o.c).join("")} / ${goal.map(o => o.c).join("")}`);
  junk.forEach((o, i) => { o.at = junkAt + .95 * (o.x - 300) / 1400 + .16 * rnd(); o.vx = (rnd() - .5) * 190; o.vr = (rnd() - .5) * 9; o.rest = GROUND + 8 + rnd() * 44; o.lie = (rnd() < .5 ? 1 : -1) * (1.2 + rnd() * .7); });
  return { junk, draw(t) {
    kept.forEach((o, i) => { const q = goal[i], k = io((t - moveAt - (q.color === RED ? 0 : .22 + i * .01)) / .6); letter({ ...q, color: q.color === RED && k < .5 ? INK : q.color }, mix(o.x, q.x, k), mix(o.y, q.y, k), mix(o.size, q.size, k), 0, 1, Math.sin(k * Math.PI)); });
    extra.forEach((o, i) => { const k = (t - moveAt - .84 - i * .03) / .2; if (k > 0) letter(o, o.x, o.y, o.size, 0, clamp(back(k), 0, 1.2)); });
    junk.forEach(o => { if (t < o.at) letter(o, o.x + (t > o.at - .25 ? 3 * Math.sin(t * 90 + o.x) : 0)); });
  }, fall(t, fade = 1) { junk.forEach(o => { const u = t - o.at; if (u < 0) return; const G = 2300, d = o.rest - o.y, T1 = Math.sqrt(2 * d / G), T2 = .3; let y, x = o.x, r;
    if (u < T1) { y = o.y + G * u * u / 2; r = o.vr * u; x += o.vx * u; } else { const v = clamp((u - T1) / T2); y = o.rest - 4 * 52 * v * (1 - v); x += o.vx * (T1 + T2 * v * .7); r = mix(o.vr * T1, Math.round(o.vr * T1 / Math.PI) * Math.PI + o.lie, v); }
    g.globalAlpha = fade; letter({ ...o, color: u < T1 ? INK : "#0d0908" }, x, y, o.size * mix(1, .74, clamp(u / T1)), r, mix(1, .5, clamp((u - T1) / T2))); g.globalAlpha = 1; }); } };
}
const K = (s, words) => { let r = [...s].map(() => "0"), from = 0; for (const w of words) { const i = s.indexOf(w, from); for (let j = 0; j < w.length; j++) r[i + j] = "1"; from = i + w.length; } return r.join(""); };
const y3 = [mid - 132, mid, mid + 132], a1 = "DUNE.PART.TWO.2024.2160P", b1 = "THE.OFFICE.US.S02E01.720P";
const dune = mess([[a1, y3[0], K(a1, ["DUNE", "PART", "TWO", "2024"])], ["WEB-DL.DDP5.1.ATMOS", y3[1]], ["H265-FLUX.MKV", y3[2]]], 150, 6, 7.25, two("DUNE PART TWO", "(2024)", 214, 214, INK, RED), o => "()".includes(o.c));
const office = mess([[b1, y3[0], K(b1, ["THE", "OFFICE", "S02E01"])], ["WEB-DL.AAC2.0", y3[1]], ["X264-GRP.MKV", y3[2]]], 150, 14.6, 15.8, two("THE OFFICE S02E01", "THE DUNDIES", 200, 200, INK, RED), o => o.color === RED);
const plain = L => ({ letters: L });
const signs = [[0, dune], [12, office], [19, plain(two("MOST RENAMERS", "STOP HERE."))], [24, plain(two("NOT SURE?", "IT ASKS YOU.", 210, 210, INK, RED))],
  [31, plain(two("SUBTITLES", "TOO EARLY?"))], [36, plain(two("IT LISTENS", "AND FIXES THEM.", 210, 210, INK, RED))], [41, plain(two("IT FINDS", "MISSING EPISODES.", 210, 210, INK, RED))],
  [47, plain(two("ONE NAME.", "ALL FOUR READ IT.", 210, 210, INK, RED))], [53, plain(two("THE WHOLE APP", "CAN BE FREE.", 210, 210, INK, RED))], [64, plain(two("PATHRENAMER", "FREE DOWNLOAD", 226, 190, RED, INK))]];
const first = s => s.letters || null;
function drawSign(t) {
  let i = signs.length - 1; while (i && t < signs[i][0]) i--; const [at, s] = signs[i], u = t - at;
  const flip = (L, u, inn) => L.forEach(o => { const k = clamp((u - (o.x - SIGN.x) / SIGN.w * .32) / .17); const v = inn ? k : 1 - k; if (v > .01) letter(o, o.x, o.y, o.size, 0, v); });
  if (i && u < .55) { const p = signs[i - 1][1]; flip(p.letters || p.final, u, false); }
  if (s.letters) i ? flip(s.letters, u - .17, true) : flip(s.letters, 9, true);
  else if (i && u < .7) flip(s.start, u - .17, true); else s.draw(t);
}
dune.final = two("DUNE PART TWO", "(2024)", 214, 214, INK, RED); office.final = two("THE OFFICE S02E01", "THE DUNDIES", 200, 200, INK, RED);
office.start = [...row(b1, 150, y3[0]), ...row("WEB-DL.AAC2.0", 150, y3[1]), ...row("X264-GRP.MKV", 150, y3[2])];

// ── the stage ────────────────────────────────────────────────────────
const fold = canvas(STAGE.w / 2 + 60, STAGE.h, (g, w, h) => { for (let x = 0; x < w; x++) { const v = .5 + .5 * Math.sin(x / 11.5 + Math.sin(x / 47)); g.fillStyle = `rgb(${66 + 128 * v ** 1.4},${8 + 16 * v},${14 + 18 * v})`; g.fillRect(x, 0, 1, h); }
  const q = g.createLinearGradient(0, 0, 0, h); q.addColorStop(0, "rgba(0,0,0,.42)"); q.addColorStop(.25, "rgba(0,0,0,0)"); q.addColorStop(.8, "rgba(0,0,0,.05)"); q.addColorStop(1, "rgba(0,0,0,.5)"); g.fillStyle = q; g.fillRect(0, 0, w, h); g.fillStyle = "#d9a544"; g.fillRect(0, h - 26, w, 9); for (let x = 0; x < w; x += 7) g.fillRect(x, h - 17, 3, 13); });
const CX = 960, sx = STAGE.x, sy = STAGE.y, sw = STAGE.w, sh = STAGE.h;
function gold(rows, a, size = 104) { if (a <= 0) return; g.globalAlpha = a; rows.forEach((s, i) => { const y = sy + sh / 2 + size * .33 + (i - (rows.length - 1) / 2) * size * 1.16 - 6; text(g, s, CX + 5, y + 7, `${size}px Shrik`, "rgba(30,0,4,.75)"); const q = g.createLinearGradient(0, y - size * .75, 0, y + 10); q.addColorStop(0, "#fff0b8"); q.addColorStop(1, "#eeb142"); text(g, s, CX, y, `${size}px Shrik`, q); }); g.globalAlpha = 1; }
const backdrop = (a = "#142b3b", b = "#0a141d") => { const q = g.createRadialGradient(CX, sy + 90, 60, CX, sy + 160, 900); q.addColorStop(0, a); q.addColorStop(1, b); g.fillStyle = q; g.fillRect(sx, sy, sw, sh); };
const F = n => `${n}px Barlow`;
function pinocchio(x, y, w, h, kind) { g.save(); box(g, x, y, w, h, 6); g.clip(); g.fillStyle = kind ? "#22413c" : "#d98a3d"; g.fillRect(x, y, w, h); g.fillStyle = kind ? "#e9b862" : "#f4e0b4"; g.beginPath(); g.arc(x + w * .36, y + h * .43, w * .23, 0, 7); g.fill();
  g.fillStyle = kind ? "#c78a3d" : "#7c3a20"; if (kind) { g.save(); g.translate(x + w * .5, y + h * .46); g.rotate(-.1); g.fillRect(0, -7, w * .42, 14); g.beginPath(); g.arc(w * .42, -10, 11, 0, 7); g.arc(w * .36, -19, 9, 0, 7); g.fillStyle = "#7fae5a"; g.fill(); g.restore(); } else { g.beginPath(); g.moveTo(x + w * .52, y + h * .39); g.lineTo(x + w * .95, y + h * .44); g.lineTo(x + w * .52, y + h * .49); g.fill(); g.beginPath(); g.moveTo(x + w * .1, y + h * .28); g.lineTo(x + w * .42, y + h * .04); g.lineTo(x + w * .62, y + h * .3); g.fill(); }
  g.fillStyle = "#241510"; g.beginPath(); g.arc(x + w * .43, y + h * .39, w * .035, 0, 7); g.fill(); g.fillStyle = kind ? "#8d3a2b" : "#a83a24"; g.beginPath(); g.moveTo(x + w * .02, y + h); g.lineTo(x + w * .2, y + h * .66); g.lineTo(x + w * .54, y + h * .66); g.lineTo(x + w * .72, y + h); g.fill(); g.restore(); }
function asks(t) { backdrop(); const k = ss(27.6, 27.9, t);
  [[sx + 54, "2019", 0], [sx + 794, "2022", 1]].forEach(([x, year, i]) => { const y = sy + 40, w = 692, h = 300; g.globalAlpha = i ? 1 : mix(1, .3, k); g.fillStyle = i && k ? "#fff" : PAPER; box(g, x, y, w, h, 10); g.fill(); pinocchio(x + 16, y + 16, 196, h - 32, i); text(g, "PINOCCHIO", x + 238, y + 104, "104px Bebas", INK, "left"); text(g, year, x + 238, y + 216, "124px Bebas", RED, "left"); g.globalAlpha = 1;
    if (i && k > 0) { g.strokeStyle = AMBER; g.lineWidth = 12 * k; box(g, x - 6, y - 6, w + 12, h + 12, 14); g.stroke(); } if (i) { const s = ss(28.0, 28.2, t); g.globalAlpha = s; g.fillStyle = "#0b7a43"; box(g, x + 236, y + 232, 420, 52, 26); g.fill(); text(g, "Picked and remembered", x + 446, y + 270, F(36), "#fff"); g.globalAlpha = 1; } }); }
const talk = [[0, 150], [210, 120], [400, 190], [650, 100], [820, 170], [1040, 90]], wave = [...Array(160)].map(() => .3 + .7 * rnd());
function listens(t) { backdrop("#15303c", "#091219"); const x = sx + 318, k = io((t - 36.4) / .9), off = mix(-92, 0, k), y1 = sy + 34, y2 = sy + 152;
  text(g, "Voices", sx + 44, y1 + 66, F(58), MINT, "left"); text(g, "Subtitles", sx + 44, y2 + 66, F(58), AMBER, "left"); g.fillStyle = "rgba(255,255,255,.06)"; g.fillRect(x - 10, y1, 1210, 96); g.fillRect(x - 10, y2, 1210, 96);
  g.save(); g.beginPath(); g.rect(x - 10, y1, 1210, 330); g.clip(); talk.forEach(([a, w]) => { for (let q = 0; q < w; q += 12) { const e = 80 * wave[(a + q) / 2 % 160 | 0] * Math.sin(Math.PI * (q + 10) / (w + 14)) ** .5; g.fillStyle = MINT; box(g, x + 40 + a + q, y1 + 48 - e / 2, 7, e, 3); g.fill(); }
    g.fillStyle = AMBER; box(g, x + 40 + a + off, y2 + 14, w, 68, 8); g.fill(); g.fillStyle = "rgba(60,30,0,.75)"; g.fillRect(x + 56 + a + off, y2 + 32, w - 32, 9); g.fillRect(x + 56 + a + off, y2 + 54, (w - 32) * .66, 9); }); g.restore();
  const a = 1 - ss(36.2, 36.4, t), b = ss(37.2, 37.4, t); g.globalAlpha = a; text(g, "The subtitles come 7.5 seconds too early.", CX, sy + 336, F(62), "#fff"); g.globalAlpha = b; text(g, "Now they fit.", CX, sy + 336, F(66), MINT); g.globalAlpha = 1; }
const gone = [5, 9, 10, 11];
function season(t) { backdrop(); const k = ss(43, 43.3, t); text(g, "The Office, season 2", sx + 44, sy + 74, F(58), "#fff", "left"); g.globalAlpha = k; text(g, "4 missing", sx + sw - 44, sy + 74, F(62), AMBER, "right"); g.globalAlpha = 1;
  for (let i = 0; i < 22; i++) { const x = sx + 44 + (i % 11) * 133, y = sy + 108 + (i / 11 | 0) * 132, m = gone.includes(i + 1), q = m ? k : 0; g.globalAlpha = mix(1, .0, q); g.fillStyle = PAPER; box(g, x, y, 121, 118, 8); g.fill(); text(g, i + 1, x + 60, y + 86, "82px Bebas", INK); g.globalAlpha = q; if (q) { g.strokeStyle = AMBER; g.lineWidth = 6; g.setLineDash([15, 10]); box(g, x + 3, y + 3, 115, 112, 8); g.stroke(); g.setLineDash([]); text(g, i + 1, x + 60, y + 86, "82px Bebas", AMBER); } g.globalAlpha = 1; } }
function four(t) { backdrop("#10222c", "#070e13"); ["Plex", "Jellyfin", "Emby", "Kodi"].forEach((n, i) => { const x = sx + 40 + i * 369, y = sy + 46, on = ss(0, .12, t - 48 - i * .4), c = ["#e5a00d", "#8f63c9", "#4caf50", "#1f9fd6"][i]; g.fillStyle = "#1a2a33"; box(g, x, y, 353, 290, 12); g.fill(); g.globalAlpha = on; g.fillStyle = PAPER; box(g, x, y, 353, 290, 12); g.fill(); g.fillStyle = c; box(g, x, y + 224, 353, 66, [0, 0, 12, 12]); g.fill(); text(g, "✓", x + 176, y + 274, F(52), "#fff"); g.globalAlpha = 1; text(g, n, x + 176, y + 148, F(84), on > .5 ? INK : "#3d525d"); }); }
function ticket(x, y, w, h, c, stub) { g.fillStyle = c; g.beginPath(); g.roundRect(x, y, w, h, 12); for (const [a, b] of [[x + stub, y], [x + stub, y + h]]) { g.moveTo(a + 16, b); g.arc(a, b, 16, 0, 7, true); } g.fill("evenodd"); g.strokeStyle = "rgba(0,0,0,.35)"; g.lineWidth = 4; g.setLineDash([4, 11]); line(g, [x + stub, y + 26], [x + stub, y + h - 26]); g.setLineDash([]); }
function tickets(t) { backdrop("#1a2f3c", "#0a131a"); const x = sx + 30, y = sy + 28, h = 328; ticket(x, y, 900, h, "#f3d58a", 222); text(g, "FREE", x + 111, y + 208, "138px Bebas", RED);
  ["Renaming, undo, Docker", "Watch folder", "Subtitle test, missing episodes", "Automatic subtitles, with your", "own OpenSubtitles account"].forEach((s, i) => text(g, s, x + 252, y + 66 + i * 57 + (i > 2 ? 6 : 0), F(46), i > 2 ? RED : INK, "left"));
  const k = back((t - 58.2) / .5), x2 = sx + 954; if (t > 58.2) { g.save(); g.translate(0, (1 - k) * 380); ticket(x2, y, 556, h, "#9fd8cf", 158); text(g, "PRO", x2 + 79, y + 166, "100px Bebas", "#0f3b45"); text(g, "$5 a year", x2 + 79, y + 216, F(32), "#0f3b45");
    ["No account?", "Pro does it for you."].forEach((s, i) => text(g, s, x2 + 182, y + 82 + i * 57, F(i ? 39 : 52), INK, "left")); ["It only costs you", "because it costs us."].forEach((s, i) => text(g, s, x2 + 182, y + 222 + i * 48, F(37), "#0f3b45", "left")); g.restore(); } }
const scenes = [[24, 31, asks], [31, 41, listens], [41, 47, season], [47, 53, four], [53, 64, tickets]];
function drawStage(t) {
  g.save(); g.beginPath(); g.rect(sx, sy, sw, sh); g.clip(); const s = scenes.find(([a, b]) => t >= a && t < b);
  let c = 1; if (s) { c = Math.max(1 - io((t - s[0] - .1) / .6), io((t - s[1] + .5) / .5)); if (c < 1) s[2](t); }
  if (c > 0) { const w = sw / 2 * mix(0, 1, c); for (const side of [0, 1]) { g.save(); if (side) { g.translate(sx + sw, 0); g.scale(-1, 1); } else g.translate(sx, 0); g.drawImage(fold, 0, sy, w + 2, sh); g.restore(); } }
  if (c === 1 || !s) { gold(["What’s playing", "tonight?"], ss(2.6, 2.9, t) * (1 - ss(5.7, 5.95, t)), 122); gold(["PathRenamer", "fixes the name."], ss(9, 9.3, t) * (1 - ss(11.8, 12, t)), 122); gold(["TV shows", "and anime, too."], ss(16.9, 17.2, t) * (1 - ss(18.8, 19, t)), 122); gold(["PathRenamer", "keeps going."], ss(22.2, 22.4, t) * (1 - ss(23.8, 24, t)), 122); if (t > 64) { gold(["Windows, Docker, NAS", ""], ss(65.4, 65.7, t), 118); g.globalAlpha = ss(65.4, 65.7, t); text(g, "royalkiller2222.github.io/PathRenamer", CX, sy + 296, F(70), "#fff"); g.globalAlpha = 1; } }
  const q = g.createLinearGradient(0, sy, 0, sy + 46); q.addColorStop(0, "rgba(0,0,0,.55)"); q.addColorStop(1, "rgba(0,0,0,0)"); g.fillStyle = q; g.fillRect(sx, sy, sw, 46); g.restore();
}
// ── the name on the roof ─────────────────────────────────────────────
const roof = on => canvas(1500, 380, (g) => { g.strokeStyle = "#2b333a"; g.lineWidth = 7; for (let x = 90; x < 1440; x += 132) line(g, [x, 210], [x, 380]); line(g, [40, 300], [1460, 300]); g.font = "196px Shrik"; g.textAlign = "center"; g.lineJoin = "round"; g.fillStyle = on ? "#7c1118" : "#1c0d10"; g.fillText("PathRenamer", 750, 236); if (on) { g.shadowColor = "#ff3d3d"; g.shadowBlur = 46; } g.strokeStyle = on ? "#ffd9c9" : "#3a2226"; g.lineWidth = 7; g.strokeText("PathRenamer", 750, 236); if (on) g.strokeText("PathRenamer", 750, 236); });
const roofOff = roof(false), roofOn = roof(true);

const world = canvas(W, H, () => {}), g = world.getContext("2d"), small = canvas(240, 135, () => {}), sg = small.getContext("2d");
function power(t) {                                                 // the sign's light: it flickers on, half dies at "stop here"
  if (t < .9) return 0; if (t < 1.5) return [1, 0, .7, .15, 1, .4][Math.floor((t - .9) * 10)] ?? 1;
  if (t > 69.2) return 1 - ss(69.2, 69.8, t); return 1 - .62 * ss(21.2, 21.3, t) * (1 - ss(22.1, 22.2, t));
}
export function seek(t) {
  const L = power(t), far = 1 - io((t - 1.2) / 1.1) + io((t - 63.6) / 1.1), z = mix(1, .705, clamp(far)), ox = W / 2 - 960 * z, oy = H - 1080 * z - 0;
  g.setTransform(1, 0, 0, 1, 0, 0); g.fillStyle = "#04070d"; g.fillRect(0, 0, W, H); g.setTransform(z, 0, 0, z, ox, oy);
  g.drawImage(dark, X0, Y0); g.globalAlpha = L; g.drawImage(lit, X0, Y0); g.globalAlpha = 1;
  const R = t > 64.6 && t < 69.5 ? 1 : t < 1.5 ? L : 1; g.drawImage(R > .5 ? roofOn : roofOff, 210, -398);
  g.fillStyle = "#3a3226"; g.fillRect(SIGN.x, SIGN.y, SIGN.w, SIGN.h); g.globalAlpha = .12 + .88 * L; g.drawImage(face, SIGN.x, SIGN.y); g.globalAlpha = 1;
  g.fillStyle = "rgba(90,60,30,.32)"; for (const y of t < 7.2 || (t > 12.2 && t < 15.8) ? [mid - 66, mid + 66] : [mid]) g.fillRect(SIGN.x, y - 2, SIGN.w, 4);
  g.save(); g.beginPath(); g.rect(SIGN.x, SIGN.y, SIGN.w, SIGN.h); g.clip(); drawSign(t); g.restore();
  // the bulbs run only while the sign changes
  const run = [[1.5, 2.6], [7.2, 8.4], [15.8, 17], [22.2, 24.6], [27.6, 28.4], [36.4, 37.4], [48, 49.8], [63.6, 65.4]].some(([a, b]) => t > a && t < b);
  bulbs.forEach(([x, y], i) => { const on = L * (run && (i + Math.floor(t * 12)) % 3 === 0 ? .12 : 1); g.fillStyle = on > .5 ? "#fff4d4" : "#6d4c26"; g.beginPath(); g.arc(x, y, 8.5, 0, 7); g.fill(); if (on > .05) { g.globalCompositeOperation = "lighter"; g.globalAlpha = on * .62; g.drawImage(warm, x - 34, y - 34, 68, 68); g.globalAlpha = 1; g.globalCompositeOperation = "source-over"; } });
  drawStage(t); if (L < 1) { g.fillStyle = `rgba(3,6,12,${(1 - L) * .72})`; g.fillRect(STAGE.x - 16, STAGE.y - 6, STAGE.w + 32, STAGE.h + 30); }
  // wet pavement: the picture above, upside down and blurred
  g.setTransform(1, 0, 0, 1, 0, 0); const gy = oy + GROUND * z, hh = H - gy; sg.globalAlpha = 1; sg.drawImage(world, 0, 0, W, gy, 0, 0, 240, 135); g.fillStyle = "#0a0f15"; g.fillRect(0, gy, W, hh + 1);
  g.save(); g.globalAlpha = .5; for (let y = 0; y < hh; y += 3) { const v = y / hh, src = 135 * (1 - v * .62) - 1; g.drawImage(small, 0, src, 240, 1, Math.sin(y * .7 + t * 1.6) * 5 * v - 4, gy + y, W + 8, 3.5); } g.restore();
  const q = g.createLinearGradient(0, gy, 0, H); q.addColorStop(0, "rgba(4,7,12,.1)"); q.addColorStop(1, "rgba(4,7,12,.72)"); g.fillStyle = q; g.fillRect(0, gy, W, hh + 1);
  g.setTransform(z, 0, 0, z, ox, oy); if (t < 22) { dune.fall(t); office.fall(t); }
  // glow around everything bright
  g.setTransform(1, 0, 0, 1, 0, 0); out.globalCompositeOperation = "source-over"; out.globalAlpha = 1; out.drawImage(world, 0, 0); sg.drawImage(world, 0, 0, 240, 135); out.globalCompositeOperation = "lighter"; out.globalAlpha = .13; out.imageSmoothingQuality = "high"; out.drawImage(small, -14, -10, W + 28, H + 20); out.globalAlpha = 1; out.globalCompositeOperation = "source-over";
  const v = out.createRadialGradient(960, 520, 640, 960, 540, 1230); v.addColorStop(0, "rgba(0,0,0,0)"); v.addColorStop(1, "rgba(0,0,0,.5)"); out.fillStyle = v; out.fillRect(0, 0, W, H);
  const b = Math.max(1 - ss(0, .5, t), ss(69.5, 70, t)); if (b) { out.fillStyle = `rgba(0,0,0,${b})`; out.fillRect(0, 0, W, H); }
}
window.seek = seek; window.LEN = LEN; window.ready = true;
