// Bänderansicht des gehosteten Panels: WebGL2 ohne Bibliothek (wenige kB statt 2,5 MB Mol*).
// Grund: Das Claude-Verzeichnis verlangt Panel-Seiten unter 2 MB mit lesbarem Code (17.12.2026).
// Steuerung wie cartoonEngine.js: {setColors, setStyle, setBackground, resetView, intro, snapshot,
// dispose}. Ohne WebGL2 wirft create(), der Aufrufer bleibt dann bei der SVG-Spur.
import { buildMesh } from "./ribbonGeometry.js";

const VERTEX = `#version 300 es
in vec3 position; in vec3 normal; in vec3 color;
uniform mat3 turn; uniform vec3 center; uniform vec2 scale, pan, outline; uniform float depth;
out vec3 vNormal; out vec3 vColor; out float vDepth;
void main() {
  vec3 p = turn * (position - center);
  vNormal = turn * normal; vColor = color; vDepth = p.z / depth;
  vec2 rim = length(vNormal.xy) > 0.001 ? normalize(vNormal.xy) * outline : vec2(0.0);
  gl_Position = vec4(p.xy * scale + pan + rim, -vDepth * 0.9, 1.0);
}`;
const FRAGMENT = `#version 300 es
precision highp float;
in vec3 vNormal; in vec3 vColor; in float vDepth;
uniform vec3 background; uniform float edge; out vec4 pixel;
void main() {
  float fog = clamp(0.5 - vDepth * 0.5, 0.0, 1.0) * 0.24;
  vec3 n = normalize(vNormal);
  float light = 0.5 + 0.38 * max(dot(n, normalize(vec3(-0.35, 0.55, 0.76))), 0.0) + 0.22 * max(n.z, 0.0);
  float shine = 0.16 * pow(max(dot(n, normalize(vec3(-0.18, 0.3, 0.94))), 0.0), 28.0);
  vec3 lit = edge > 0.5 ? vec3(0.13) : vColor * light + shine;
  pixel = vec4(mix(lit, background, fog), 1.0);
}`;

const rgb = (hex) => [1, 3, 5].map((i) => parseInt(String(hex).slice(i, i + 2), 16) / 255);

// 3×3 zeilenweise
const IDENTITY = [1, 0, 0, 0, 1, 0, 0, 0, 1];
const times = (a, b) => a.map((_, i) => {
  const r = Math.floor(i / 3) * 3, c = i % 3;
  return a[r] * b[c] + a[r + 1] * b[c + 3] + a[r + 2] * b[c + 6];
});
const aroundY = (t) => [Math.cos(t), 0, Math.sin(t), 0, 1, 0, -Math.sin(t), 0, Math.cos(t)];
const aroundX = (t) => [1, 0, 0, 0, Math.cos(t), -Math.sin(t), 0, Math.sin(t), Math.cos(t)];

function program(gl) {
  const p = gl.createProgram();
  for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(p, shader);
  }
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p) || "shader failed");
  return p;
}

export async function create(container, scene, options = {}) {
  const { segs, frame } = scene;
  // Einzelne Reste ergeben kein Band: der Aufrufer zeigt dann die Spur
  if (!segs.some((seg) => seg.ca.length > 1)) throw new Error("no ribbon for isolated residues");
  const canvas = document.createElement("canvas");
  canvas.style.cssText = "position:absolute;inset:0;width:100%;height:100%;display:block;touch-action:none;cursor:grab";
  canvas.setAttribute("data-cartoon", "");
  const gl = canvas.getContext("webgl2", { antialias: true, preserveDrawingBuffer: true, alpha: false });
  if (!gl) throw new Error("no WebGL2 context");
  const shader = program(gl);
  gl.useProgram(shader);
  const at = Object.fromEntries(["turn", "center", "scale", "pan", "outline", "depth", "background", "edge"]
    .map((name) => [name, gl.getUniformLocation(shader, name)]));
  container.appendChild(canvas);

  let { colors } = scene;
  let background = rgb(options.background || "#ffffff");
  let style = options.style || "cartoon";
  let turn = IDENTITY, zoom = 1, pan = [0, 0], pending = 0, animation = 0;
  const residues = segs.reduce((sum, seg) => sum + seg.ca.length, 0);
  let zSum = 0;
  for (const seg of segs) for (const p of seg.ca) zSum += p[2];
  const center = [frame.cx, frame.cy, zSum / Math.max(1, residues)];
  let depth = 1;
  for (const seg of segs) for (const p of seg.ca) depth = Math.max(depth, Math.hypot(p[0] - center[0], p[1] - center[1], p[2] - center[2]));
  depth += 4;

  const buffers = { position: gl.createBuffer(), normal: gl.createBuffer(), color: gl.createBuffer(), index: gl.createBuffer() };
  let mesh = null;
  const upload = (name, data, type, normalized) => {
    const where = gl.getAttribLocation(shader, name);
    gl.bindBuffer(gl.ARRAY_BUFFER, buffers[name]);
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(where);
    gl.vertexAttribPointer(where, 3, type, normalized, 0, 0);
  };
  const paint = () => {
    const table = segs.map((seg) => seg.ca.map((_, i) => rgb(colors.get(`${seg.chain.id}:${seg.seq0 + i}`) || scene.fallback).map((v) => Math.round(v * 255))));
    const out = new Uint8Array((mesh.owner.length / 2) * 3);
    for (let v = 0; v < mesh.owner.length / 2; v++) out.set(table[mesh.owner[2 * v]][mesh.owner[2 * v + 1]], 3 * v);
    upload("color", out, gl.UNSIGNED_BYTE, true);
  };
  const shape = () => {
    const big = residues > 700;
    mesh = buildMesh(segs, { trace: style === "trace", steps: big ? 6 : 9, around: big ? 16 : 24 });
    upload("position", mesh.positions, gl.FLOAT, false);
    upload("normal", mesh.normals, gl.FLOAT, false);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, buffers.index);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, mesh.index, gl.STATIC_DRAW);
    paint();
  };

  // Pixel je Å in Ruhelage: die Box der Struktur passt in die Fläche
  const fit = () => Math.min(canvas.clientWidth / (2 * frame.halfW), canvas.clientHeight / (2 * frame.halfH)) || 1;
  const draw = () => {
    const w = Math.max(1, canvas.clientWidth), h = Math.max(1, canvas.clientHeight);
    const size = fit() * zoom;
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.clearColor(...background, 1);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.enable(gl.DEPTH_TEST);
    gl.enable(gl.CULL_FACE);
    gl.uniformMatrix3fv(at.turn, true, turn);
    gl.uniform3fv(at.center, center);
    gl.uniform2f(at.scale, (2 * size) / w, (2 * size) / h);
    gl.uniform2f(at.pan, (2 * pan[0]) / w, (-2 * pan[1]) / h);
    gl.uniform1f(at.depth, depth);
    gl.uniform3fv(at.background, background);
    // Umriss: Rückseiten um gut 1 px nach außen geschoben, darüber die Vorderseiten
    for (const edge of [1, 0]) {
      gl.cullFace(edge ? gl.FRONT : gl.BACK);
      gl.uniform1f(at.edge, edge);
      gl.uniform2f(at.outline, (edge * 2.4) / w, (edge * 2.4) / h);
      gl.drawElements(gl.TRIANGLES, mesh.index.length, gl.UNSIGNED_INT, 0);
    }
  };
  const request = () => {
    pending ||= requestAnimationFrame(() => { pending = 0; draw(); });
  };
  const resize = () => {
    const ratio = Math.min(2, window.devicePixelRatio || 1);
    const w = Math.max(1, Math.round(canvas.clientWidth * ratio)), h = Math.max(1, Math.round(canvas.clientHeight * ratio));
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    draw();
  };
  const stop = () => { cancelAnimationFrame(animation); animation = 0; };

  const pointers = new Map();
  const spread = () => { const [a, b] = [...pointers.values()]; return Math.hypot(a.x - b.x, a.y - b.y); };
  const zoomBy = (factor) => { zoom = Math.min(12, Math.max(0.4, zoom * factor)); request(); };
  const on = {
    pointerdown: (ev) => {
      stop();
      pointers.set(ev.pointerId, { x: ev.clientX, y: ev.clientY, move: ev.button === 2 || ev.shiftKey });
      canvas.setPointerCapture?.(ev.pointerId);
      canvas.style.cursor = "grabbing";
    },
    pointermove: (ev) => {
      const last = pointers.get(ev.pointerId);
      if (!last) return;
      const dx = ev.clientX - last.x, dy = ev.clientY - last.y;
      const before = pointers.size === 2 ? spread() : 0;
      last.x = ev.clientX;
      last.y = ev.clientY;
      if (before) zoomBy(spread() / before);
      else if (last.move) pan = [pan[0] + dx, pan[1] + dy];
      else turn = times(times(aroundX(dy * 0.01), aroundY(dx * 0.01)), turn);
      request();
    },
    pointerup: (ev) => {
      pointers.delete(ev.pointerId);
      if (!pointers.size) canvas.style.cursor = "grab";
    },
    // Bloßes Rad scrollt den Chat; Pinch und Strg/⌘+Rad zoomen
    wheel: (ev) => {
      if (!ev.ctrlKey && !ev.metaKey) return;
      ev.preventDefault();
      stop();
      zoomBy(Math.exp(-Math.max(-60, Math.min(60, ev.deltaY)) * 0.008));
    },
    contextmenu: (ev) => ev.preventDefault(),
    webglcontextlost: () => options.onLost?.(),
  };
  on.pointercancel = on.pointerup;
  for (const [name, fn] of Object.entries(on)) canvas.addEventListener(name, fn, { passive: false });

  const dispose = () => {
    stop();
    cancelAnimationFrame(pending);
    observer?.disconnect();
    for (const [name, fn] of Object.entries(on)) canvas.removeEventListener(name, fn);
    gl.getExtension("WEBGL_lose_context")?.loseContext();
    canvas.remove();
  };
  const observer = typeof ResizeObserver !== "undefined" ? new ResizeObserver(resize) : null;
  try {
    shape();
    resize();
  } catch (err) {
    dispose();
    throw err;
  }
  observer?.observe(container);

  return {
    canvas,
    async setColors(next) { colors = next; paint(); request(); },
    async setStyle(next) { if (next !== style) { style = next; shape(); request(); } },
    setBackground(color) { background = rgb(color); request(); },
    resetView() { stop(); turn = IDENTITY; zoom = 1; pan = [0, 0]; request(); },
    /** Um `angle` gedreht starten und in `ms` zur Ruhelage auslaufen. */
    intro(angle, ms) {
      stop();
      const start = performance.now();
      const step = (now) => {
        const t = Math.min(1, Math.max(0, (now - start) / ms));
        turn = aroundY(angle * (1 - t) ** 3);
        draw();
        animation = t < 1 ? requestAnimationFrame(step) : 0;
      };
      animation = requestAnimationFrame(step);
    },
    /** PNG des aktuellen Bildes in `scale`-facher Auflösung (data:-URL). */
    async snapshot(scale = 3) {
      const { width, height } = canvas;
      const limit = Math.min(4096, gl.getParameter(gl.MAX_RENDERBUFFER_SIZE)) / Math.max(canvas.clientWidth, canvas.clientHeight, 1);
      canvas.width = Math.round(canvas.clientWidth * Math.min(scale, limit));
      canvas.height = Math.round(canvas.clientHeight * Math.min(scale, limit));
      try {
        draw();
        return { url: canvas.toDataURL("image/png"), width: canvas.width, height: canvas.height };
      } finally {
        canvas.width = width;
        canvas.height = height;
        draw();
      }
    },
    dispose,
  };
}
