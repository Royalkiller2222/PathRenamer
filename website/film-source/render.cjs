// node render.cjs FIRST LAST FPS out.mp4: pictures FIRST..LAST of the film (serve this folder on port 8757)
const { chromium } = require("playwright"), { spawn } = require("child_process");
const [a, b, fps] = process.argv.slice(2, 5).map(Number), out = process.argv[5];
(async () => {
  const br = await chromium.launch({ args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] }), p = await br.newPage({ viewport: { width: 1920, height: 1080 } });
  p.on("pageerror", e => { console.log("ERR", e.message); process.exit(1); });
  await p.goto("http://127.0.0.1:8757/index.html"); await p.waitForFunction("window.ready", null, { timeout: 60000 });
  const f = spawn("ffmpeg", ["-v", "error", "-y", "-f", "image2pipe", "-c:v", "mjpeg", "-r", "" + fps, "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "12", "-pix_fmt", "yuv420p", "-threads", "1", out], { stdio: ["pipe", "inherit", "inherit"] });
  for (let i = a; i < b; i++) {
    const d = await p.evaluate(async t => { await seek(t); return document.getElementById("c").toDataURL("image/jpeg", .96); }, i / fps);
    if (!f.stdin.write(Buffer.from(d.split(",")[1], "base64"))) await new Promise(r => f.stdin.once("drain", r));
  }
  f.stdin.end(); await new Promise(r => f.on("close", r)); await br.close(); console.log("done");
})();
