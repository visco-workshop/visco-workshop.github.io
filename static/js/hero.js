/* The hero of the home page, drawn live as 3D Gaussian splats with WebGL 2.
   A field of Gaussians drifts in depth while the camera orbits slowly. Every
   24 seconds the Gaussians of the logo fly in from the field, tile after tile
   along the diagonal, hold the logo, and scatter back. The still image is
   the logo formed, seen from where the orbit starts, and it stays when
   WebGL 2 is missing, when the reader prefers reduced motion or saves data,
   and when anything fails. tools/make_images.py writes the splats. */
(() => {
  "use strict";

  const root = document.documentElement;
  const art = document.querySelector(".hero-art[data-splats]");
  const reduce = matchMedia("(prefers-reduced-motion: reduce)");
  const showStill = () => root.classList.remove("hero-wait");
  if (!art || reduce.matches || !window.WebGL2RenderingContext || !window.DecompressionStream
      || (navigator.connection && navigator.connection.saveData)) {
    showStill();
    return;
  }

  const NAVY = [10 / 255, 20 / 255, 48 / 255];
  const MAX_WIDTH = 1600;   // the canvas is at most this many pixels wide, then scaled
  // In seconds: the length of the loop; when, within it, the logo starts to
  // gather and to scatter; how long one Gaussian flies each way; and the time
  // at which the scene is exactly the still image.
  const LOOP = 24, GATHER = 0.8, SCATTER = 15, FLY_IN = 2.2, FLY_OUT = 2.4, STILL = 7;

  // Each Gaussian arrives in camera space with its covariance; the shader
  // projects it to the screen as 3D Gaussian splatting does (with the
  // Jacobian of the perspective) and draws a quad over three standard deviations.
  const SPLAT_VS = `#version 300 es
    precision highp float;
    layout(location = 0) in vec2 corner;
    layout(location = 1) in vec3 center;
    layout(location = 2) in vec3 covA;
    layout(location = 3) in vec3 covB;
    layout(location = 4) in vec4 color;
    uniform float focal;
    uniform vec2 middle;
    uniform vec3 view;
    uniform vec2 canvas;
    uniform float dilation;
    out vec2 local;
    out vec4 tint;
    void main() {
      float z = center.z;
      if (z < 1.0) {
        gl_Position = vec4(0.0, 0.0, 2.0, 1.0);
        return;
      }
      float j0 = focal / z, jx = -focal * center.x / (z * z), jy = -focal * center.y / (z * z);
      float s = view.x * view.x;
      float a = (j0 * j0 * covA.x + 2.0 * j0 * jx * covA.z + jx * jx * covB.z) * s + dilation;
      float b = (j0 * j0 * covA.y + j0 * jy * covA.z + jx * j0 * covB.y + jx * jy * covB.z) * s;
      float d = (j0 * j0 * covB.x + 2.0 * j0 * jy * covB.y + jy * jy * covB.z) * s + dilation;
      float mid = 0.5 * (a + d);
      float radius = sqrt(max(0.25 * (a - d) * (a - d) + b * b, 0.0));
      float major = sqrt(mid + radius), minor = sqrt(max(mid - radius, 0.01));
      vec2 axis = abs(b) < 1e-6 ? (a >= d ? vec2(1.0, 0.0) : vec2(0.0, 1.0)) : normalize(vec2(b, mid + radius - a));
      local = corner * 3.0;
      vec2 position = view.yz + (middle + focal * center.xy / z) * view.x
        + local.x * major * axis + local.y * minor * vec2(-axis.y, axis.x);
      gl_Position = vec4(position.x / canvas.x * 2.0 - 1.0, 1.0 - position.y / canvas.y * 2.0, 0.0, 1.0);
      tint = color;
    }`;

  const SPLAT_FS = `#version 300 es
    precision highp float;
    in vec2 local;
    in vec4 tint;
    out vec4 outColor;
    void main() {
      float q = dot(local, local);
      if (q > 9.0) discard;
      float a = min(0.99, tint.a * exp(-0.5 * q));
      outColor = vec4(tint.rgb * a, a);
    }`;

  // A 32-bit integer hash and a number in [0, 1) from it, for what is not stored.
  const lowbias = (x) => {
    x ^= x >>> 16;
    x = Math.imul(x, 0x7feb352d);
    x ^= x >>> 15;
    x = Math.imul(x, 0x846ca68b);
    x ^= x >>> 16;
    return x >>> 0;
  };
  const random = (i, k) => lowbias(i * 16 + k) / 4294967296;
  const smooth = (a, b, x) => {
    const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
    return t * t * (3 - 2 * t);
  };
  const ease = (x) => {
    const t = Math.min(1, Math.max(0, x));
    return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
  };

  // The rotation matrix (by rows) of the quaternion w, x, y, z, written into out.
  function rotation(w, x, y, z, out = new Float64Array(9)) {
    const n = Math.hypot(w, x, y, z) || 1;
    w /= n; x /= n; y /= n; z /= n;
    out[0] = 1 - 2 * (y * y + z * z); out[1] = 2 * (x * y - w * z); out[2] = 2 * (x * z + w * y);
    out[3] = 2 * (x * y + w * z); out[4] = 1 - 2 * (x * x + z * z); out[5] = 2 * (y * z - w * x);
    out[6] = 2 * (x * z - w * y); out[7] = 2 * (y * z + w * x); out[8] = 1 - 2 * (x * x + y * y);
    return out;
  }

  // The covariance R diag(s^2) R^T, as its six distinct entries, written into out at at.
  function covariance(r, s0, s1, s2, out, at) {
    const a = s0 * s0, b = s1 * s1, c = s2 * s2;
    out[at] = r[0] * r[0] * a + r[1] * r[1] * b + r[2] * r[2] * c;
    out[at + 1] = r[0] * r[3] * a + r[1] * r[4] * b + r[2] * r[5] * c;
    out[at + 2] = r[0] * r[6] * a + r[1] * r[7] * b + r[2] * r[8] * c;
    out[at + 3] = r[3] * r[3] * a + r[4] * r[4] * b + r[5] * r[5] * c;
    out[at + 4] = r[3] * r[6] * a + r[4] * r[7] * b + r[5] * r[8] * c;
    out[at + 5] = r[6] * r[6] * a + r[7] * r[7] * b + r[8] * r[8] * c;
  }

  // Entry row, col of q^T h, for q and h given by rows.
  const entry = (q, h, row, col) => q[row] * h[col] + q[3 + row] * h[3 + col] + q[6 + row] * h[6 + col];

  async function load(url) {
    const response = await fetch(url);
    if (!response.ok) throw new Error(`${url} answered ${response.status}`);
    let bytes = new Uint8Array(await response.arrayBuffer());
    if (bytes[0] === 0x1f && bytes[1] === 0x8b) {
      const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
      bytes = new Uint8Array(await new Response(stream).arrayBuffer());
    }
    const length = new DataView(bytes.buffer).getUint32(0, true);
    const head = JSON.parse(new TextDecoder().decode(bytes.subarray(4, 4 + length)));
    const n = head.count;
    let at = 4 + length;
    const take = (Type, count) => {
      const part = new Type(bytes.buffer, at, count);
      at += Math.ceil(count * Type.BYTES_PER_ELEMENT / 4) * 4;
      return part;
    };
    return { head, n, spot: take(Uint16Array, n * 3), size: take(Uint8Array, n * 3),
             turn: take(Int8Array, n * 4), color: take(Uint8Array, n * 4), tile: take(Uint8Array, n) };
  }

  function program(gl, vs, fs) {
    const made = gl.createProgram();
    for (const [type, text] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, text);
      gl.compileShader(shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader));
      gl.attachShader(made, shader);
    }
    gl.linkProgram(made);
    if (!gl.getProgramParameter(made, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(made));
    const names = {};
    const count = gl.getProgramParameter(made, gl.ACTIVE_UNIFORMS);
    for (let i = 0; i < count; i++) {
      const name = gl.getActiveUniform(made, i).name;
      names[name] = gl.getUniformLocation(made, name);
    }
    return { made, u: names };
  }

  async function start() {
    const data = await load(art.dataset.splats);
    const { head, n } = data;
    const [refW, refH] = head.frame;
    const focal = head.focal;
    const span = head.span;
    const value = (v, [lo, hi], steps) => lo + (v / steps) * (hi - lo);

    // Where each Gaussian rests and its shape there; for those of the logo,
    // also where they drift, how they spin and how much larger they are
    // while away from the logo.
    const home = new Float32Array(n * 3), sizes = new Float32Array(n * 3), turns = [];
    const rest = new Float32Array(n * 6), tint = new Float32Array(n * 4), logo = [];
    for (let i = 0; i < n; i++) {
      const z = value(data.spot[i * 3 + 2], span.z, 65535);
      const x = value(data.spot[i * 3], span.x, 65535), y = value(data.spot[i * 3 + 1], span.y, 65535);
      home.set([(x - refW / 2) * z / focal, (y - refH / 2) * z / focal, z], i * 3);
      for (let k = 0; k < 3; k++) sizes[i * 3 + k] = Math.exp(value(data.size[i * 3 + k], span.size, 255)) * z / focal;
      const q = data.turn.subarray(i * 4, i * 4 + 4);
      turns.push(rotation(q[0], q[1], q[2], q[3]));
      covariance(turns[i], sizes[i * 3], sizes[i * 3 + 1], sizes[i * 3 + 2], rest, i * 6);
      for (let k = 0; k < 4; k++) tint[i * 4 + k] = data.color[i * 4 + k] / 255;
      const tile = data.tile[i];
      if (tile !== 255) {
        const cz = 30 + 65 * random(i, 2);
        const axis = [random(i, 3) - 0.5, random(i, 4) - 0.5, random(i, 5) - 0.5];
        const norm = Math.hypot(...axis) || 1;
        logo.push({ i, from: [(-200 + 2800 * random(i, 0) - refW / 2) * cz / focal,
                              (-150 + 1500 * random(i, 1) - refH / 2) * cz / focal, cz],
                    axis: axis.map((v) => v / norm), angle: 6.2832 * random(i, 6), spin: 0.4 + 0.8 * random(i, 7),
                    grow: 1 + 0.6 * random(i, 8), delay: 0.22 * ((tile % 4) + Math.floor(tile / 4)) + 0.5 * random(i, 9),
                    phase: [6.2832 * random(i, 10), 6.2832 * random(i, 11), 6.2832 * random(i, 12)] });
      }
    }
    const logoCenter = [(head.logo[0] - refW / 2) * head.logoDepth / focal,
                        (head.logo[1] - refH / 2) * head.logoDepth / focal, head.logoDepth];
    const drift = Array.from({ length: n }, (_, i) => [0.1 + 0.15 * random(i, 13), 6.2832 * random(i, 14),
                                                        6.2832 * random(i, 15)]);

    const canvas = document.createElement("canvas");
    canvas.className = "hero-canvas";
    canvas.setAttribute("aria-hidden", "true");
    const gl = canvas.getContext("webgl2", { alpha: false, antialias: false, depth: false, stencil: false,
                                             powerPreference: "low-power" });
    if (!gl) throw new Error("no WebGL 2 context");
    const splat = program(gl, SPLAT_VS, SPLAT_FS);
    const u = splat.u;

    const quad = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, quad);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    const instances = new Float32Array(n * 13);
    const instanceBuffer = gl.createBuffer();
    const array = gl.createVertexArray();
    gl.bindVertexArray(array);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, instanceBuffer);
    gl.bufferData(gl.ARRAY_BUFFER, instances.byteLength, gl.DYNAMIC_DRAW);
    for (const [location, size, offset] of [[1, 3, 0], [2, 3, 3], [3, 3, 6], [4, 4, 9]]) {
      gl.enableVertexAttribArray(location);
      gl.vertexAttribPointer(location, size, gl.FLOAT, false, 52, offset * 4);
      gl.vertexAttribDivisor(location, 1);
    }
    gl.bindVertexArray(null);
    gl.useProgram(splat.made);
    gl.uniform1f(u.focal, focal);
    gl.uniform2f(u.middle, refW / 2, refH / 2);
    gl.uniform1f(u.dilation, head.dilation);

    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "hero-toggle";
    toggle.innerHTML = '<svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">'
      + '<path class="pause" d="M4 3h3v10H4zM9 3h3v10H9z"/><path class="play" d="M5 2.5v11l8.5-5.5z"/></svg>';

    let size = null;
    let cssView = [1, 0, 0];
    function layout() {
      const w = art.clientWidth, h = art.clientHeight;
      if (!w || !h) return false;
      const ratio = Math.min(window.devicePixelRatio || 1, 2, MAX_WIDTH / w);
      // Where the still image sits in its box (CSS object-position), so the canvas matches it.
      const place = getComputedStyle(art.querySelector("img")).objectPosition.split(/\s+/)
        .map((v) => (v.endsWith("%") ? parseFloat(v) / 100 : parseFloat(v) === 0 ? 0 : NaN));
      const across = Number.isFinite(place[0]) ? place[0] : 1;
      const down = Number.isFinite(place[1]) ? place[1] : 0.4;
      const s = Math.max(w / refW, h / refH);
      cssView = [s, (w - refW * s) * across, (h - refH * s) * down];
      const cw = Math.round(w * ratio), ch = Math.round(h * ratio);
      if (canvas.width !== cw || canvas.height !== ch) {
        canvas.width = cw;
        canvas.height = ch;
      }
      size = { cw, ch, ratio };
      return true;
    }

    const intro = root.classList.contains("hero-wait");
    // In the opening the time starts at 0, with the field gathering into the
    // logo; over the still image it starts at the time of the still image.
    const offset = intro ? 0 : STILL;
    const aim = { x: 0, y: 0 }, lean = { x: 0, y: 0 };
    let paused = false, visible = true, running = false, removed = false;
    let origin = performance.now(), stoppedAt = 0, stopped = 0, last = offset, dirty = true;
    const clock = () => offset + (performance.now() - origin - stopped) / 1000;
    const place = new Float32Array(n * 3), shape = new Float32Array(n * 6), alpha = new Float32Array(n);
    const light = new Float32Array(n).fill(1);
    const keys = new Uint16Array(n), counts = new Uint32Array(4097), order = new Uint32Array(n);
    const spin = new Float64Array(9), turned = new Float64Array(9), full = new Float64Array(9);
    const half = new Float64Array(9);

    function draw(t, dt) {
      if (dirty && !layout()) return;
      dirty = false;
      const k = 1 - Math.exp(-dt * 2.5);
      lean.x += (aim.x - lean.x) * k;
      lean.y += (aim.y - lean.y) * k;
      const since = t - STILL;
      const fade = intro ? smooth(0, 1.2, t) : 1;

      // The field drifts, and is exactly at rest at the time of the still image.
      for (let i = 0; i < n; i++) {
        const [w, p1, p2] = drift[i];
        const z = home[i * 3 + 2], reach = 0.5 * z / 40;
        place[i * 3] = home[i * 3] + reach * (Math.sin(w * since + p1) - Math.sin(p1));
        place[i * 3 + 1] = home[i * 3 + 1] + reach * (Math.sin(0.8 * w * since + p2) - Math.sin(p2));
        place[i * 3 + 2] = z;
        alpha[i] = tint[i * 4 + 3] * (sizes[i * 3] * focal / z < 2.5 ? 0.7 + 0.3 * Math.cos(3 * w * since) : 1);
      }
      shape.set(rest);
      // The logo: away from it, each of its Gaussians drifts across the hero, spins, grows, dims and fades.
      const phase = ((t % LOOP) + LOOP) % LOOP;
      for (const g of logo) {
        const i = g.i;
        const e = ease((phase - GATHER - g.delay) / FLY_IN) - ease((phase - SCATTER - g.delay) / FLY_OUT);
        const f = g.from, p = g.phase;
        for (let a = 0; a < 3; a++) {
          const away = f[a] + 0.6 * (f[2] / 40) * (a === 2 ? 0.5 : 1) * Math.sin((0.21 - 0.04 * a) * t + p[a]);
          const there = home[i * 3 + a] + (a < 2 ? 0.04 * e * (Math.sin(1.3 * since + p[a]) - Math.sin(p[a])) : 0);
          place[i * 3 + a] = away + (there - away) * e;
        }
        place[i * 3 + 2] -= 5 * Math.sin(Math.PI * e);
        alpha[i] = tint[i * 4 + 3] * (0.2 + 0.8 * e);
        light[i] = 0.55 + 0.45 * e;
        if (e < 1) {
          const angle = (1 - e) * (g.angle + g.spin * t);
          const sine = Math.sin(angle / 2);
          rotation(Math.cos(angle / 2), g.axis[0] * sine, g.axis[1] * sine, g.axis[2] * sine, spin);
          const r = turns[i];
          for (let row = 0; row < 3; row++) {
            for (let col = 0; col < 3; col++) {
              turned[row * 3 + col] = r[row * 3] * spin[col] + r[row * 3 + 1] * spin[3 + col]
                + r[row * 3 + 2] * spin[6 + col];
            }
          }
          const grow = 1 + (g.grow - 1) * (1 - e);
          covariance(turned, sizes[i * 3] * grow, sizes[i * 3 + 1] * grow, sizes[i * 3 + 2] * grow, shape, i * 6);
        }
      }

      // The camera turns about the centre of the logo, and is at rest at the time of the still image.
      const yaw = 0.07 * Math.sin(2 * Math.PI * since / 31) + 0.05 * lean.x;
      const pitch = 0.025 * Math.sin(2 * Math.PI * since / 23) + 0.02 * lean.y;
      const cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
      // q = Ry(yaw) Rx(pitch), by rows; a point p goes to camera space as c + q^T (p - c).
      const q = [cy, sy * sp, sy * cp, 0, cp, -sp, -sy, cy * sp, cy * cp];
      const [mx, my, mz] = logoCenter;
      counts.fill(0);
      for (let i = 0; i < n; i++) {
        const dx = place[i * 3] - mx, dy = place[i * 3 + 1] - my, dz = place[i * 3 + 2] - mz;
        const z = mz + q[2] * dx + q[5] * dy + q[8] * dz;
        place[i * 3] = mx + q[0] * dx + q[3] * dy + q[6] * dz;
        place[i * 3 + 1] = my + q[1] * dx + q[4] * dy + q[7] * dz;
        place[i * 3 + 2] = z;
        keys[i] = 4095 - Math.min(4095, Math.max(0, Math.round((z - 5) * 32)));
        counts[keys[i] + 1]++;
      }
      // Far to near, by a counting sort on depth.
      for (let b = 1; b <= 4096; b++) counts[b] += counts[b - 1];
      for (let i = 0; i < n; i++) order[counts[keys[i]]++] = i;
      for (let j = 0; j < n; j++) {
        const i = order[j], o = j * 13, s = i * 6;
        instances[o] = place[i * 3];
        instances[o + 1] = place[i * 3 + 1];
        instances[o + 2] = place[i * 3 + 2];
        // The covariance in camera space, q^T S q.
        full[0] = shape[s]; full[1] = shape[s + 1]; full[2] = shape[s + 2];
        full[3] = shape[s + 1]; full[4] = shape[s + 3]; full[5] = shape[s + 4];
        full[6] = shape[s + 2]; full[7] = shape[s + 4]; full[8] = shape[s + 5];
        for (let row = 0; row < 3; row++) {
          for (let col = 0; col < 3; col++) {
            half[row * 3 + col] = full[row * 3] * q[col] + full[row * 3 + 1] * q[3 + col] + full[row * 3 + 2] * q[6 + col];
          }
        }
        instances[o + 3] = entry(q, half, 0, 0);
        instances[o + 4] = entry(q, half, 0, 1);
        instances[o + 5] = entry(q, half, 0, 2);
        instances[o + 6] = entry(q, half, 1, 1);
        instances[o + 7] = entry(q, half, 1, 2);
        instances[o + 8] = entry(q, half, 2, 2);
        instances[o + 9] = tint[i * 4] * light[i];
        instances[o + 10] = tint[i * 4 + 1] * light[i];
        instances[o + 11] = tint[i * 4 + 2] * light[i];
        instances[o + 12] = alpha[i] * fade;
      }

      gl.viewport(0, 0, size.cw, size.ch);
      gl.clearColor(NAVY[0], NAVY[1], NAVY[2], 1);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      gl.useProgram(splat.made);
      gl.uniform3fv(u.view, cssView.map((v) => v * size.ratio));
      gl.uniform2f(u.canvas, size.cw, size.ch);
      gl.bindBuffer(gl.ARRAY_BUFFER, instanceBuffer);
      gl.bufferSubData(gl.ARRAY_BUFFER, 0, instances);
      gl.bindVertexArray(array);
      gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, n);
      gl.bindVertexArray(null);
    }

    function tick() {
      if (!running) return;
      requestAnimationFrame(tick);
      const t = clock();
      draw(t, Math.min(0.1, Math.max(0, t - last)));
      last = t;
    }

    function update() {
      const go = visible && !paused && !removed;
      if (go === running) return;
      running = go;
      if (go) {
        stopped += performance.now() - stoppedAt;
        requestAnimationFrame(tick);
      } else {
        stoppedAt = performance.now();
      }
    }

    function remove() {
      removed = true;
      running = false;
      canvas.remove();
      toggle.remove();
      showStill();
    }

    function name() {
      const text = paused ? "Play the animation" : "Pause the animation";
      toggle.setAttribute("aria-label", text);
      toggle.title = text;
      toggle.classList.toggle("is-paused", paused);
    }

    if (!layout()) throw new Error("the hero has no size");
    draw(offset, 0);
    art.appendChild(canvas);
    art.closest(".hero").appendChild(toggle);
    name();
    // In the opening the canvas starts dark, like the hero behind it; over the
    // still image it fades in where it matches the image.
    canvas.classList.add(intro ? "is-on" : "is-fading");
    requestAnimationFrame(() => {
      canvas.classList.add("is-on");
      setTimeout(showStill, 700);
    });

    toggle.addEventListener("click", () => {
      paused = !paused;
      name();
      update();
    });
    const hero = art.closest(".hero");
    hero.addEventListener("pointermove", (event) => {
      if (event.pointerType !== "mouse") return;
      const r = hero.getBoundingClientRect();
      aim.x = ((event.clientX - r.left) / r.width) * 2 - 1;
      aim.y = ((event.clientY - r.top) / r.height) * 2 - 1;
    }, { passive: true });
    hero.addEventListener("pointerleave", () => {
      aim.x = 0;
      aim.y = 0;
    });
    new ResizeObserver(() => {
      dirty = true;
      if (!running && !removed) draw(last, 0);
    }).observe(art);
    new IntersectionObserver((entries) => {
      visible = entries[entries.length - 1].isIntersecting;
      update();
    }).observe(hero);
    canvas.addEventListener("webglcontextlost", remove);
    reduce.addEventListener("change", () => {
      if (reduce.matches) remove();
    });
    origin = performance.now();
    stoppedAt = origin;
    update();
  }

  start().catch(() => {
    document.querySelectorAll(".hero-canvas, .hero-toggle").forEach((node) => node.remove());
    showStill();
  });
})();
