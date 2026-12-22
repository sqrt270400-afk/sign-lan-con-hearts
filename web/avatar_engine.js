// Shared, local software-rendered MPFB portrait. No external scripts or camera uploads.
const signPoses = new Map(Object.entries({"请":1,"卡":2,"禁止":3,"拼":4,"二":5,"两片":5,"吃饭":6,"你好":7}));
const Portrait = (() => {
  let engine, failure;
  const surfaces = new WeakMap();
  async function read(name) {
    const r = await fetch("/static/avatar/" + name);
    if (!r.ok) throw new Error(name + ": " + r.status);
    return r;
  }
  const ready = Promise.all([
    read("portrait.wasm").then(r => r.arrayBuffer()).then(data => WebAssembly.instantiate(data)),
    read("female.bin.gz").then(async r => {
      const raw = await r.arrayBuffer();
      // Some servers transparently decode .gz via Content-Encoding.
      if (new Uint8Array(raw)[0] !== 31) return raw;
      const stream = new Blob([raw]).stream().pipeThrough(new DecompressionStream("gzip"));
      return new Response(stream).arrayBuffer();
    })
  ]).then(([module, model]) => {
    const api = module.instance.exports;
    if (model.byteLength > 36 * 1024 ** 2) throw new Error("角色文件过大");
    new Uint8Array(api.memory.buffer, api.buffer(), model.byteLength).set(new Uint8Array(model));
    if (!api.load(model.byteLength)) throw new Error("角色文件损坏");
    engine = api;
    return true;
  }).catch(err => {
    failure = err;
    console.error("女性角色加载失败", err);
    return false;
  });

  function paint(ctx, width, height, controls) {
    if (!engine) {
      ctx.fillStyle = "#c7dfec";
      ctx.font = "13px sans-serif";
      ctx.fillText(failure ? "角色加载失败，请检查本地资源" : "正在载入女性角色…", 14, height/2);
      return;
    }
    if (!surfaces.has(ctx)) {
      const layer = document.createElement("canvas");
      layer.width = Math.round(width * 1.5);
      layer.height = Math.round(height * 1.5);
      surfaces.set(ctx, layer.getContext("2d"));
    }
    const surface = surfaces.get(ctx), layer = surface.canvas;
    const w = layer.width, h = layer.height;
    const ptr = engine.render(w, h, performance.now()/1000 % 3600, ...controls);
    if (!ptr) throw new Error("角色视口超出限制");
    const rgba = new Uint8ClampedArray(engine.memory.buffer, ptr, w*h*4);
    surface.putImageData(new ImageData(rgba, w, h), 0, 0);
    ctx.drawImage(layer, 0, 0, width, height);
  }

  function expression(token, progress) {
    if (!token) return [0, 0, .08, 0, 0, .018, .47];
    const text = token.nmf_expression || "", gloss = token.gloss || "";
    const negative = /摇头|否定|禁止/.test(text + gloss);
    const ask = /扬眉|疑问|提问/.test(text);
    const warn = /皱眉|警示|强调/.test(text);
    if (token.action_id === "text") return [0,0,0,0,0,0,0];
    const pose = signPoses.get(gloss) || 0;
    const ramp = Math.min(1, Math.max(0, Math.sin(progress*Math.PI)*2));
    return [pose, progress, .08 + .85*ask*ramp, (warn ? .87 : negative ? .55 : 0)*ramp,
      .95*negative*ramp, (text.includes("口型") ? .8 : .42)*ramp,
      .47 + ramp*(text.includes("微笑") ? .25 : warn || negative ? -.47 : -.27)];
  }
  return {paint, expression, ready, loading: () => !engine && !failure};
})();

class SignAvatarRenderer {
  constructor(canvasId) {
    this.canvas = document.getElementById(canvasId);
    this.ctx = this.canvas ? this.canvas.getContext("2d") : null;
    this.queue = [];
    this.currentIdx = -1;
    this.tokenElapsed = 0;
    this.lastTime = performance.now();
    this.fps = 0;
    this.frameCount = 0;
    this.fpsTimer = performance.now();
    this.onTokenChange = null;
    this.onFinish = null;
    this.playbackSpeed = 1;
    this.paused = false;
    this.progress = 0;
  }

  setPlaybackSpeed(factor) {
    this.playbackSpeed = Math.max(0.1, Math.min(2.0, Number(factor) || 0.5));
  }

  playGlossSequence(tokens, onTokenChange, onFinish) {
    this.lastTime = performance.now();
    this.paused = false;
    this.progress = 0;
    this.queue = tokens || [];
    this.currentIdx = this.queue.length ? 0 : -1;
    this.tokenElapsed = 0;
    this.onTokenChange = onTokenChange;
    this.onFinish = onFinish;
    if (this.currentIdx === 0 && this.onTokenChange) {
      this.onTokenChange(0, this.queue[0]);
    }
  }

  stop() {
    this.paused = false;
    this.progress = this.tokenElapsed = 0;
    this.onTokenChange = this.onFinish = null;
    this.queue = [];
    this.currentIdx = -1;
  }

  step(now) {
    if (!this.ctx) return;
    const dt = Math.max(0, Math.min(125, now - this.lastTime));
    this.lastTime = now;

    if (this.paused && this.frameReady) return;
    // 统计实时 FPS
    this.frameCount++;
    if (now - this.fpsTimer >= 600) {
      this.fps = Math.min(60, Math.round((this.frameCount * 1000) / (now - this.fpsTimer)));
      this.frameCount = 0;
      this.fpsTimer = now;
      const fpsEl = document.getElementById("sidebar-fps");
      if (fpsEl) fpsEl.textContent = `${this.fps} fps`;
    }

    let activeToken = null;
    let progress = 0;

    if (this.currentIdx >= 0 && this.currentIdx < this.queue.length) {
      activeToken = this.queue[this.currentIdx];
      const dur = (activeToken.duration_ms || 360) + (activeToken.coarticulation_ms ?? 180);
      if (!this.paused && !Portrait.loading()) this.tokenElapsed += dt * this.playbackSpeed;
      progress = Math.min(1, this.tokenElapsed / dur);

      if (this.tokenElapsed >= dur) {
        this.currentIdx++;
        this.tokenElapsed = 0;
        if (this.currentIdx < this.queue.length) {
          activeToken = this.queue[this.currentIdx];
          progress = 0;
          if (this.onTokenChange) this.onTokenChange(this.currentIdx, activeToken);
        } else {
          this.currentIdx = -1;
          activeToken = null;
          if (this.onFinish) this.onFinish();
        }
      }
    }

    if (activeToken) this.progress = (this.currentIdx + progress) / this.queue.length;
    else if (this.currentIdx < 0 && this.queue.length) this.progress = 1;
    const {width, height} = this.canvas;
    this.ctx.fillStyle = "#112737";
    this.ctx.fillRect(0, 0, width, height);
    Portrait.paint(this.ctx, width, height, Portrait.expression(activeToken, progress));
    this.frameReady = !Portrait.loading();
  }
}

window.SignAvatarRenderer = SignAvatarRenderer;
