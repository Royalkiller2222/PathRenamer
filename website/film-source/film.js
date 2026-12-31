/* The app itself: real windows of PathRenamer (pictures from shoot.py) in close-up, one short
   sentence beside them. The camera moves first and then stands still while there is something
   to read. await seek(t) draws any moment. */
import * as T from "three";
export const LEN = 74;
const W = 1920, H = 1080, out = document.getElementById("c").getContext("2d");
await Promise.all(["700 90px Fig", "400 40px Fig"].map(f => document.fonts.load(f)));
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), mix = (a, b, k) => a + (b - a) * k;
const ss = (a, b, t) => { t = clamp((t - a) / (b - a)); return t * t * (3 - 2 * t); };
const io = t => { t = clamp(t); return t < .5 ? 8 * t ** 4 : 1 - (-2 * t + 2) ** 4 / 2; }, ease = t => 1 - (1 - clamp(t)) ** 4;

const gl = new T.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true, alpha: true }); gl.setSize(W, H, false); gl.outputColorSpace = T.LinearSRGBColorSpace;
const scene = new T.Scene(), D = 2600, cam = new T.PerspectiveCamera(2 * Math.atan(H / 2 / D) * 180 / Math.PI, W / H, 10, 9000); cam.position.z = D;

// ── pictures, loaded when they are needed ────────────────────────────
const store = new Map();
async function pic(name) {
  if (!store.has(name)) {
    const file = /^(play|player)/.test(name) ? `shots/${name}.png.jpg` : `shots/${name}.png`;
    const b = await createImageBitmap(await (await fetch(file)).blob(), { imageOrientation: "flipY" }), t = new T.Texture(b); t.flipY = false; t.anisotropy = 8; t.needsUpdate = true; store.set(name, t);
    if (store.size > 16) { const old = store.keys().next().value; store.get(old).dispose(); store.get(old).image.close(); store.delete(old); }
  } else { const t = store.get(name); store.delete(name); store.set(name, t); }
  return store.get(name);
}
// ── a window: title bar, soft shadow, round corners, and a spotlight on the part that matters ──
const BAR = 34, bars = {};
function bar(w, title) {
  const k = w + title; if (bars[k]) return bars[k]; const c = document.createElement("canvas"); c.width = w * 2.4; c.height = BAR * 2.4; const g = c.getContext("2d"); g.scale(2.4, 2.4);
  g.fillStyle = "#1d1e22"; g.fillRect(0, 0, w, BAR); if (icon.complete) g.drawImage(icon, 11, 8, 18, 18); g.fillStyle = "#c9ccd2"; g.font = "400 13px Fig"; g.textBaseline = "middle"; g.fillText(title, 37, 18); g.strokeStyle = "#b9bcc3"; g.lineWidth = 1.1;
  const x = w - 24; g.beginPath(); g.moveTo(x - 5, 12); g.lineTo(x + 5, 22); g.moveTo(x + 5, 12); g.lineTo(x - 5, 22); g.moveTo(x - 91, 17); g.lineTo(x - 81, 17); g.stroke(); g.strokeRect(x - 47.5, 12.5, 9, 9);
  const t = new T.CanvasTexture(c); t.anisotropy = 8; return bars[k] = t;
}
const icon = new Image(); icon.src = "icon-192.png"; await icon.decode();
const shader = () => new T.ShaderMaterial({ transparent: true, uniforms: { m: { value: null }, b: { value: null }, m2: { value: null }, k: { value: 0 }, s: { value: new T.Vector2() }, r: { value: new T.Vector4() }, dim: { value: 0 }, a: { value: 1 }, sweep: { value: -1 } },
  vertexShader: "varying vec2 v;void main(){v=uv;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}",
  fragmentShader: `varying vec2 v;uniform sampler2D m,b,m2;uniform vec2 s;uniform vec4 r;uniform float dim,a,k,sweep;
float bx(vec2 p,vec2 h,float q){vec2 d=abs(p)-h+q;return length(max(d,0.))+min(max(d.x,d.y),0.)-q;}
void main(){vec2 p=vec2(v.x*s.x,(1.-v.y)*s.y);float y=p.y-${BAR}.;vec2 u=vec2(v.x,1.-y/(s.y-${BAR}.));vec3 c=y<0.?texture2D(b,vec2(v.x,1.-p.y/${BAR}.)).rgb:mix(texture2D(m,u).rgb,texture2D(m2,u).rgb,k);
float f=bx(vec2(p.x,y)-r.xy-r.zw*.5,r.zw*.5,10.);c*=mix(1.,mix(1.,.38,dim),smoothstep(0.,26.,f));
float e=bx(p-s*.5,s*.5,11.),w=fwidth(e);c=c*1.10+.012;c+=.26*smoothstep(-1.8,-.4,e);float q=(p.x+p.y*.45)/(s.x*1.4);c+=.10*exp(-pow((q-sweep)*9.,2.));gl_FragColor=vec4(c,a*(1.-smoothstep(-w,w*.2,e)));}` });
const shadowTex = (() => { const c = document.createElement("canvas"); c.width = c.height = 256; const g = c.getContext("2d"); g.filter = "blur(22px)"; g.fillStyle = "#000"; g.fillRect(52, 52, 152, 152); return new T.CanvasTexture(c); })();
const arrow = (() => { const c = document.createElement("canvas"); c.width = c.height = 128; const g = c.getContext("2d"); g.shadowColor = "rgba(0,0,0,.6)"; g.shadowBlur = 10; g.shadowOffsetY = 4; g.beginPath(); [[20, 12], [20, 92], [40, 74], [54, 106], [70, 99], [56, 68], [84, 66]].forEach(([x, y], i) => i ? g.lineTo(x, y) : g.moveTo(x, y)); g.closePath(); g.fillStyle = "#fff"; g.fill(); g.shadowColor = "transparent"; g.lineWidth = 5; g.strokeStyle = "#111"; g.lineJoin = "round"; g.stroke(); return new T.CanvasTexture(c); })();
const ringTex = (() => { const c = document.createElement("canvas"); c.width = c.height = 128; const g = c.getContext("2d"); g.strokeStyle = "#fff"; g.lineWidth = 9; g.beginPath(); g.arc(64, 64, 54, 0, 7); g.stroke(); return new T.CanvasTexture(c); })();
const unit = new T.PlaneGeometry(1, 1), pool = [];
function Win(i) {
  if (pool[i]) return pool[i]; const g = new T.Group(), inner = new T.Group(); g.add(inner); const tex = (map, o = {}) => new T.MeshBasicMaterial({ map, transparent: true, depthTest: false, depthWrite: false, ...o });
  const sh = new T.Mesh(unit, tex(shadowTex, { opacity: .85 })), m = new T.Mesh(unit, shader()), cur = new T.Mesh(unit, tex(arrow)), ring = new T.Mesh(unit, tex(ringTex)); m.material.depthTest = false; [sh, m, ring, cur].forEach((x, j) => { x.renderOrder = i * 10 + j; inner.add(x); }); scene.add(g); return pool[i] = { g, inner, sh, m, cur, ring };
}
/* o: {pic, next, k, size:[w,h], title, pose:{fx,fy,x,y,z,ry,rx,rz}, focus:[x,y,w,h], dim, a, cursor:[x,y], press, sweep}
   The point (fx,fy) of the window lies at (x,y) on the screen, z screen pixels per window pixel. */
async function show(i, o) {
  const w = Win(i), [sw, sh0] = o.size, sh = sh0 + BAR, p = o.pose; w.g.visible = (o.a ?? 1) > .004; if (!w.g.visible) return;
  w.g.position.set(p.x - W / 2, H / 2 - p.y, p.d || 0); w.g.rotation.set((p.rx || 0) * Math.PI / 180, (p.ry || 0) * Math.PI / 180, (p.rz || 0) * Math.PI / 180); w.g.scale.setScalar(p.z);
  w.inner.position.set(-p.fx, p.fy + BAR, 0); w.m.scale.set(sw, sh, 1); w.m.position.set(sw / 2, -sh / 2, 0); w.sh.scale.set(sw * 1.68, sh * 1.72, 1); w.sh.position.set(sw / 2, -sh / 2 - 34, -1); w.sh.material.opacity = .8 * (o.a ?? 1);
  const u = w.m.material.uniforms; u.m.value = await pic(o.pic); u.m2.value = o.next ? await pic(o.next) : u.m.value; u.k.value = o.next ? o.k : 0; u.b.value = bar(sw, o.title || "PathRenamer"); u.s.value.set(sw, sh); u.r.value.set(...(o.focus || [0, 0, sw, sh0])); u.dim.value = o.focus ? (o.dim ?? 1) : 0; u.a.value = o.a ?? 1; u.sweep.value = o.sweep ?? -1;
  w.cur.visible = w.ring.visible = !!o.cursor; if (o.cursor) { const s = 62 / p.z, [x, y] = o.cursor, q = o.press ?? -1, d = q > 0 && q < .2 ? .86 : 1; w.cur.scale.set(s * d, s * d, 1); w.cur.position.set(x + s * .34, -y - BAR - s * .4, 2); w.cur.material.opacity = o.a ?? 1; w.ring.visible = q > 0 && q < .5; w.ring.scale.setScalar(mix(20, 120, ease(q / .5)) / p.z); w.ring.position.set(x, -y - BAR, 2); w.ring.material.opacity = 1 - q / .5; }
}
const lerp = (a, b, k) => Object.fromEntries(["fx", "fy", "x", "y", "z", "ry", "rx", "rz", "d"].map(n => [n, mix(a[n] || 0, b[n] || 0, k)]));
const track = (t, keys) => { let p = keys[0][1]; for (const [at, q, dur = 1.1] of keys.slice(1)) if (t > at) p = lerp(p, q, io((t - at) / dur)); return { ...p, ry: (p.ry || 0) + .45 * Math.sin(t * .35) }; };
const path = (t, pts) => { let p = pts[0][1]; for (const [at, q, dur = .8] of pts.slice(1)) if (t > at) { const k = io((t - at) / dur); p = [mix(p[0], q[0], k), mix(p[1], q[1], k)]; } return p; };

// ── words ────────────────────────────────────────────────────────────
function say(t, a, b, rows, { x = 112, y = 540, size = 118, sub, align = "left", color = "#fff", subAt = .5, width } = {}) {
  if (t < a || t > b) return; const end = 1 - ss(b - .3, b, t), lh = size * 1.06, all = rows.length * lh + (sub ? 44 + sub.length * 58 : 0); let yy = y - all / 2 + size * .8;
  out.textAlign = align; out.textBaseline = "alphabetic";
  rows.forEach((s, i) => { const k = ease((t - a - i * .09) / .6); out.save(); out.beginPath(); out.rect(0, yy - size, W, size * 1.32); out.clip(); out.globalAlpha = end * clamp(k * 1.6); out.font = `700 ${size}px Fig`; out.letterSpacing = `${-size * .024}px`; out.fillStyle = Array.isArray(color) ? color[i] : color; out.fillText(s, x, yy + (1 - k) * size * .9); out.restore(); yy += lh; });
  yy += 26; (sub || []).forEach((s, i) => { const k = ss(0, .45, t - a - subAt - i * .08); out.globalAlpha = end * k; out.font = "400 43px Fig"; out.letterSpacing = "0px"; out.fillStyle = "rgba(255,255,255,.80)"; out.fillText(s, x, yy); yy += 58; }); out.globalAlpha = 1;
}
const names = ["Plex", "Jellyfin", "Emby", "Kodi"], GREEN = "#6ff0a5", YELLOW = "#ffd769";
// ── light behind the windows: a colour for each part of the film ─────
const lights = [[0, "#1fa574", 1420, 400], [13, "#3a6be0", 960, 620], [18.5, "#56637a", 960, 540], [21.6, "#1fa574", 960, 540], [24, "#7d4fd6", 960, 700], [32, "#c98f1d", 1350, 420], [44, "#2590cc", 1400, 420], [51, "#7d4fd6", 1400, 480], [57, "#1fa574", 1400, 440], [66.6, "#1fa574", 960, 520]];
let tint = [6, 8, 10];
function backdrop(t) {
  let i = lights.length - 1; while (i && t < lights[i][0]) i--; const a = lights[Math.max(0, i - 1)], b = lights[i], k = i ? ss(b[0], b[0] + 1.1, t) : 1, c = new T.Color(a[1]).lerp(new T.Color(b[1]), k), x = mix(a[2], b[2], k), y = mix(a[3], b[3], k), rgb = [c.r, c.g, c.b].map(v => Math.round(255 * new T.Color(v, v, v).convertLinearToSRGB().r)).join();
  tint = rgb.split(",").map(v => Math.round(5 + v * .115)); out.globalAlpha = 1; out.fillStyle = "#07090b"; out.fillRect(0, 0, W, H); const g = out.createRadialGradient(x, y, 0, x, y, 1350); g.addColorStop(0, `rgba(${rgb},1)`); g.addColorStop(.45, `rgba(${rgb},.40)`); g.addColorStop(1, `rgba(${rgb},0)`); out.fillStyle = g; out.fillRect(0, 0, W, H);
}
const MAIN = [1120, 830], P2 = n => String(n).padStart(2, "0"), P3 = n => String(n).padStart(3, "0");
export async function seek(t) {
  pool.forEach(w => { w.g.visible = false; });
  // 1. the messy names, then the clean ones
  if (t < 13.6) {
    const a = 1 - ss(12.55, 12.95, t), rows = t < 6.9 ? 0 : Math.min(5, 1 + Math.floor((t - 6.9) / .34));
    const pose = track(t, [[0, { fx: 560, fy: 420, x: 1350, y: 1500, z: 1.1, rx: 34, ry: -30 }], [.2, { fx: 180, fy: 250, x: 1350, y: 520, z: 2.95, rx: 3, ry: -11 }, 1.7], [5.0, { fx: 800, fy: 210, x: 1330, y: 480, z: 1.45, rx: 3, ry: -10 }, 1.0], [6.6, { fx: 905, fy: 372, x: 1345, y: 550, z: 2.62, rx: 2, ry: -8 }, 1.1]]);
    await show(0, { pic: `movie-${rows}`, size: MAIN, pose, a, focus: t < 5 ? [27, 170, 301, 152] : [716, 176, 370, 304], dim: t < 5 ? ss(1.9, 2.3, t) : ss(8.8, 9.2, t), cursor: t > 4.7 && t < 7.4 ? path(t, [[0, [640, 420]], [5.0, [1040, 50], 1.1]]) : null, press: t - 6.35, sweep: mix(-.3, 1.4, ss(.6, 2.4, t)) });
  }
  // 2. all kinds
  if (t > 12.8 && t < 19) { const k = i => ease((t - 12.95 - i * .14) / 1.0), q = ss(18.4, 18.9, t); for (const [i, n, x, ry, d] of [[1, "tv", 420, 24, -260], [2, "anime", 1500, -24, -260], [3, "movie-5", 960, 0, 0]]) await show(i, { pic: n, size: MAIN, pose: { fx: 560, fy: 400, x: mix(960, x, k(i - 1)), y: 690 + (1 - k(i - 1)) * 700, z: i === 3 ? .86 : .82, ry: ry + .4 * Math.sin(t * .4), rx: 4, d }, a: (1 - q) * clamp(k(i - 1) * 2), sweep: mix(-.3, 1.4, ss(13.8, 15.4, t)) }); }
  // 3. not sure
  if (t > 23.8 && t < 32.4) { const k = ease((t - 24.1) / 1.0), q = ss(31.9, 32.3, t), done = ss(29.6, 29.9, t); await show(0, { pic: "match", size: [920, 480], pose: { fx: 460, fy: 215, x: 960, y: 700 + (1 - k) * 700, z: 1.7, rx: mix(20, 4, k), ry: .5 * Math.sin(t * .4) }, a: (1 - q) * clamp(k * 2), focus: done ? [24, 106, 414, 192] : [24, 106, 864, 192], dim: Math.max(ss(26, 26.4, t) * .8, done), cursor: t > 27.4 ? path(t, [[0, [560, 380]], [28.1, [300, 269], 1.0]]) : null, press: t - 29.4, sweep: mix(-.3, 1.4, ss(24.8, 26.2, t)) }); }
  // 4. subtitles
  if (t > 31.8 && t < 44.5) {
    let n = "player-found", next, k; if (t > 37.4) { n = `player-move-${P2(Math.round(clamp((t - 37.4) / 1.2) * 36))}`; } if (t > 38.65) { n = "player-fixed"; next = null; } if (t > 40.6) { n = `play-${P3(clamp(Math.floor((t - 40.6) * 23.8), 0, 65))}`; }
    const pose = track(t, [[31.8, { fx: 500, fy: 380, x: 1380, y: 1500, z: 1.1, rx: 30, ry: -26 }], [32.0, { fx: 300, fy: 150, x: 1220, y: 400, z: 2.0, rx: 3, ry: -9 }, 1.3], [35.4, { fx: 640, fy: 160, x: 1230, y: 400, z: 1.75, rx: 3, ry: -9 }, 1.0], [37.1, { fx: 540, fy: 565, x: 1330, y: 600, z: 1.62, rx: 2, ry: -7 }, .9], [39.8, { fx: 500, fy: 380, x: 1290, y: 540, z: 1.12, rx: 3, ry: -9 }, 1.0]]);
    await show(1, { pic: n, next, k, size: [1000, 760], title: "Test Subtitles", pose, a: 1 - ss(44, 44.4, t), focus: t < 37 ? [10, 46, 980, 60] : [10, 540, 980, 92], dim: t < 37 ? ss(33.4, 33.8, t) * (1 - ss(36.7, 37, t)) : ss(37.2, 37.6, t) * (1 - ss(39.6, 40, t)), cursor: t > 35 && t < 37.9 ? path(t, [[0, [700, 330]], [35.4, [948, 79], 1.2]]) : null, press: t - 36.85, sweep: mix(-.3, 1.4, ss(32.6, 34, t)) });
  }
  // 5. missing episodes
  if (t > 43.8 && t < 51.4) { const pose = track(t, [[43.8, { fx: 480, fy: 330, x: 1380, y: 1500, z: 1.1, rx: 30, ry: -26 }], [44.0, { fx: 335, fy: 505, x: 1330, y: 540, z: 2.0, rx: 3, ry: -9 }, 1.3]]); await show(0, { pic: "library", size: [960, 660], title: "Check My Library", pose, a: 1 - ss(50.9, 51.3, t), focus: [14, 446, 640, 134], dim: ss(45.6, 46, t), sweep: mix(-.3, 1.4, ss(44.7, 46, t)) }); }
  // 6. the servers
  if (t > 50.8 && t < 57.4) { const i = clamp(Math.floor((t - 52.2) / .75), 0, 3), pose = track(t, [[50.8, { fx: 430, fy: 320, x: 1380, y: 1500, z: 1.1, rx: 30, ry: -26 }], [51.0, { fx: 520, fy: 396, x: 1330, y: 540, z: 1.72, rx: 3, ry: -9 }, 1.2]]); await show(1, { pic: "server-" + names[i].toLowerCase(), size: [860, 640], title: "Settings", pose, a: 1 - ss(56.9, 57.3, t), focus: [186, 290, 658, 222], dim: ss(52, 52.3, t) * .8, sweep: mix(-.3, 1.4, ss(51.6, 52.8, t)) }); }
  // 7. free
  if (t > 56.8 && t < 67.2) { const pro = t > 62.3, pose = track(t, [[56.8, { fx: 430, fy: 280, x: 1380, y: 1500, z: 1.1, rx: 30, ry: -26 }], [57.0, { fx: 520, fy: 330, x: 1370, y: 560, z: 1.62, rx: 3, ry: -9 }, 1.3], [61.8, { fx: 520, fy: 110, x: 1370, y: 540, z: 1.66, rx: 3, ry: -9 }, 1.1]]); await show(0, { pic: "own", next: "pro", k: ss(62.1, 62.5, t), size: [860, 560], title: "Settings", pose, a: 1 - ss(66.6, 67, t), focus: pro ? [186, 18, 660, 184] : [186, 258, 660, 176], dim: pro ? ss(62.7, 63, t) : ss(58.4, 58.8, t) * (1 - ss(61.7, 62, t)), sweep: mix(-.3, 1.4, ss(57.8, 59, t)) }); }
  // 8. the end: six styles behind the name
  if (t > 66.6) { const S = ["classic", "marquee", "departures", "ink", "mixtape", "dusk"]; for (let i = 0; i < 6; i++) { const k = ease((t - 66.8 - i * .09) / 1.2), col = i % 3 - 1, row = i / 3 | 0; await show(i, { pic: "style-" + S[i], size: MAIN, pose: { fx: 560, fy: 415, x: 960 + col * 660 + (row ? 60 : -60), y: 250 + row * 590 + (1 - k) * 620, z: .54, rx: 10, rz: -4, ry: 0 }, a: k * mix(1, .34, ss(68, 68.8, t)) }); } }
  gl.render(scene, cam); backdrop(t); out.drawImage(gl.domElement, 0, 0);
  const shade = (a, side) => { if (a <= 0) return; const g = side ? out.createLinearGradient(0, 0, 1000, 0) : out.createRadialGradient(960, 540, 100, 960, 540, 1100); if (side) { g.addColorStop(0, `rgba(${tint},${.94 * a})`); g.addColorStop(.55, `rgba(${tint},${.80 * a})`); g.addColorStop(1, `rgba(${tint},0)`); } else { g.addColorStop(0, `rgba(6,10,9,${.88 * a})`); g.addColorStop(1, `rgba(6,10,9,${.35 * a})`); } out.fillStyle = g; out.fillRect(0, 0, W, H); };
  shade(ss(1, 2, t) * (1 - ss(12.6, 13, t)) + ss(32.6, 33.2, t) * (1 - ss(43.9, 44.3, t)) + ss(44.6, 45.2, t) * (1 - ss(50.8, 51.2, t)) + ss(51.6, 52.2, t) * (1 - ss(56.8, 57.2, t)) + ss(57.6, 58.2, t) * (1 - ss(66.5, 66.9, t)), true); shade(ss(67.8, 68.8, t), false);
  say(t, 1.5, 5.2, ["Messy", "in."]); say(t, 7.0, 12.9, ["Clean", "out."], { sub: ["Every new name,", "before anything moves."], color: ["#fff", GREEN], subAt: 1.6 });
  say(t, 13.7, 18.5, ["Movies, TV shows, anime."], { x: 960, y: 170, align: "center", size: 116 });
  say(t, 19.0, 21.6, ["Most renamers", "stop here."], { x: 960, align: "center", size: 168 }); say(t, 21.7, 24, ["PathRenamer", "keeps going."], { x: 960, align: "center", size: 168, color: ["#fff", GREEN] });
  say(t, 24.8, 29.7, ["Not sure? It asks."], { x: 960, y: 170, align: "center", size: 124 }); say(t, 29.8, 32, ["And it remembers."], { x: 960, y: 170, align: "center", size: 124, color: GREEN });
  say(t, 33.0, 37.1, ["Subtitles", "too early?"], { size: 112 }); say(t, 37.3, 44, ["One click."], { size: 116, color: GREEN, sub: ["It listens to the film", "and moves them all."], subAt: 1.4 });
  if (t > 33.4 && t < 44.2) { out.globalAlpha = .62 * ss(33.4, 33.9, t) * (1 - ss(43.8, 44.2, t)); out.font = "400 25px Fig"; out.letterSpacing = "0px"; out.textAlign = "left"; out.fillStyle = "#fff"; out.fillText("Film in the player: Tears of Steel, © Blender Foundation, CC BY 3.0", 112, 1024); out.globalAlpha = 1; }
  say(t, 45.0, 51, ["It finds", "missing", "episodes."], { size: 116 });
  if (t > 51.6 && t < 57.1) { const e = 1 - ss(56.8, 57.1, t); say(t, 51.6, 57.1, ["Works with"], { size: 62, y: 262 }); names.forEach((n, i) => { const on = ss(0, .2, t - 52.2 - i * .75); out.globalAlpha = e * mix(.24, 1, on) * ss(51.8, 52.1, t); out.font = "700 118px Fig"; out.letterSpacing = "-3px"; out.textAlign = "left"; out.fillStyle = "#fff"; out.fillText(n, 112, 432 + i * 136); }); out.globalAlpha = 1; }
  say(t, 58.0, 62.1, ["The whole", "app can", "be free."], { size: 116, color: ["#fff", "#fff", GREEN], sub: ["Use your own", "OpenSubtitles account."], subAt: .9 });
  say(t, 62.4, 66.8, ["No account?", "Pro, $5", "a year."], { size: 108, sub: ["It only costs you", "because it costs us."], subAt: .9 });
  if (t > 68.2) { const k = ease((t - 68.2) / .7); out.globalAlpha = k; out.drawImage(icon, 960 - 74, 270 + (1 - k) * 60, 148, 148); out.globalAlpha = 1; say(t, 68.4, 99, ["PathRenamer"], { x: 960, y: 520, align: "center", size: 176 }); say(t, 69.0, 99, ["Free for Windows and Docker"], { x: 960, y: 672, align: "center", size: 62, color: GREEN }); say(t, 69.4, 99, ["royalkiller2222.github.io/PathRenamer"], { x: 960, y: 790, align: "center", size: 52 }); }
  const b = Math.max(1 - ss(0, .5, t), ss(73.4, 74, t)); if (b) { out.fillStyle = `rgba(0,0,0,${b})`; out.fillRect(0, 0, W, H); }
}
window.seek = seek; window.ready = true;
