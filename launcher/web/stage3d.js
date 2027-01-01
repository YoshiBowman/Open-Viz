"use strict";
// Draws a stage: the shapes the core gives of a rig's things, in WebGL, from above, from the front,
// from the side or in perspective. It knows nothing of shows or of editing: the Stage editor
// (stage.js) and the presentation page use it alike.
//
// Metres, X to stage left (the audience's right), Y upstage, Z up. A matrix is 16 numbers, column by
// column, as WebGL has them.
class Stage3D {
  constructor(canvas) {
    this.canvas = canvas;
    const gl = this.gl = canvas.getContext("webgl2", { antialias: true, alpha: false, powerPreference: "high-performance" });
    if (!gl) throw new Error("This window cannot draw in 3D (WebGL 2 is not available).");
    this.shapes = new Map();      // by key: buffers, and the box each fills
    this.batches = new Map();     // by key: the things drawn with it
    this.view = { mode: "plan", centre: [0, 0, 3], span: 16, yaw: -30, pitch: 28 };    // span: metres from the window's top to its foot, at the centre
    this.background = [0.071, 0.078, 0.094];
    this.lens = 40 * Math.PI / 180;    // how much it sees from top to bottom, in perspective
    this.look = null;             // the rig lit: see setLook
    this.lines = [];              // [{ from, to, colour: [r, g, b, a], when: "under", "on" or "over" }]
    this.width = this.height = 1;
    this._build();
    canvas.addEventListener("webglcontextlost", (event) => { event.preventDefault(); this.lost = true; });
    canvas.addEventListener("webglcontextrestored", () => { this.lost = false; this._build(); const kept = [...this.shapes]; this.shapes.clear(); for (const [key, shape] of kept) this.setShape(key, shape.given); if (this.onrestored) this.onrestored(); });
  }

  _build() {
    const gl = this.gl;
    const program = (vertex, fragment) => {
      const made = gl.createProgram();
      for (const [kind, text] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
        const shader = gl.createShader(kind);
        gl.shaderSource(shader, text);
        gl.compileShader(shader);
        if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS) && !gl.isContextLost()) throw new Error(gl.getShaderInfoLog(shader));
        gl.attachShader(made, shader);
      }
      gl.linkProgram(made);
      return made;
    };
    const bind = (made, names) => Object.fromEntries(names.map((name) => [name, gl.getUniformLocation(made, name)]));
    // A point is a share of its shape's box; the three rows of its matrix, its tint and its number are the instance's.
    this.solid = program(`#version 300 es
      layout(location = 0) in vec3 share; layout(location = 1) in vec4 colour;
      layout(location = 2) in vec4 rowX; layout(location = 3) in vec4 rowY; layout(location = 4) in vec4 rowZ;
      layout(location = 5) in vec4 tint; layout(location = 6) in vec4 number; layout(location = 7) in vec4 glow;
      uniform mat4 toWindow; out vec3 at; out vec4 worn; flat out vec4 dyed; flat out vec4 named; flat out vec4 lit;
      void main() { vec4 p = vec4(share, 1.0); at = vec3(dot(rowX, p), dot(rowY, p), dot(rowZ, p)); worn = colour; dyed = tint; named = number; lit = glow; gl_Position = toWindow * vec4(at, 1.0); }`,
      `#version 300 es
      precision highp float; in vec3 at; in vec4 worn; flat in vec4 dyed; flat in vec4 named; flat in vec4 lit;
      uniform int picking; uniform vec3 toEye; uniform int lamps; uniform highp sampler2D lampOf; uniform float ambient; uniform vec3 eye; uniform bool wide; out vec4 seen;
      void main() {
        if (picking == 1) { seen = named; return; }
        if (picking == 2) { uint deep = uint(gl_FragCoord.z * 16777215.0); seen = vec4(float(deep & 255u), float((deep >> 8) & 255u), float((deep >> 16) & 255u), 255.0) / 255.0; return; }
        if (named.w < 0.75 && mod(floor(gl_FragCoord.x) + floor(gl_FragCoord.y), 2.0) < 0.5) discard;
        vec3 face = normalize(cross(dFdx(at), dFdy(at)));
        bool marked = dyed.a > 0.29 && dyed.r > 0.9;    // selected, or under the pointer: to be seen in a lit rig too
        if (lamps >= 0) {    // lit by the rig: every light whose cone this place is in, as far as that light reaches
          if (worn.a > 0.25 && !marked) { vec3 shows = lit.a > 0.0 ? lit.rgb : vec3(0.02); seen = vec4(wide ? pow(shows, vec3(2.2)) * 2.5 : shows, 1.0); return; }
          vec3 body = pow(0.06 + 0.94 * worn.rgb, vec3(2.2)), sum = vec3(ambient) * (0.5 + 0.5 * abs(dot(face, normalize(vec3(0.3, -0.5, 0.8))))) * exp(-length(at - eye) * 0.035);
          for (int n = 0; n < lamps; n += 1) {
            vec4 a = texelFetch(lampOf, ivec2(0, n), 0), b = texelFetch(lampOf, ivec2(1, n), 0), c = texelFetch(lampOf, ivec2(2, n), 0);
            vec3 away = at - a.xyz; float far = length(away), along = dot(away, b.xyz) / max(far, 0.01);
            if (along < a.w || far > b.w) continue;
            float cosine = abs(dot(face, away)) / max(far, 0.01);
            sum += c.rgb * smoothstep(a.w, c.w, along) * cosine / max(far * far, 0.25) * (1.0 - smoothstep(b.w * 0.94, b.w, far));
          }
          if (marked) { body = mix(body, pow(dyed.rgb, vec3(2.2)), dyed.a); sum = sum * 0.5 + vec3(0.9 * (0.5 + 0.5 * abs(dot(face, toEye)))); }
          seen = vec4(wide ? body * sum : pow(1.0 - exp(-body * sum * 1.6), vec3(1.0 / 2.2)), 1.0);
          return;
        }
        vec3 light = normalize(toEye + vec3(0.35, -0.2, 0.6));
        float lit = 0.38 + 0.62 * abs(dot(face, light));
        vec3 body = (0.17 + 0.83 * worn.rgb) * lit;
        if (worn.a > 0.75) body = vec3(1.0, 0.93, 0.78) * (0.75 + 0.25 * lit);          // a lens
        else if (worn.a > 0.25) body = vec3(0.27, 0.34, 0.46) * (0.7 + 0.3 * lit);         // the face of an LED panel
        if (worn.a > 0.25 && dyed.a < 0.5) { seen = vec4(body, 1.0); return; }
        seen = vec4(mix(body, dyed.rgb * (0.45 + 0.55 * lit), dyed.a), 1.0);
      }`);
    this.solidAt = bind(this.solid, ["toWindow", "picking", "toEye", "lamps", "lampOf", "ambient", "eye", "wide"]);
    // The glare round a lens that looks this way.
    this.halo = program(`#version 300 es
      layout(location = 0) in vec2 corner; layout(location = 2) in vec4 from; layout(location = 3) in vec4 way; layout(location = 4) in vec4 colour;
      uniform mat4 toWindow; uniform vec3 eye; uniform vec3 across; uniform vec3 above; out vec2 where; flat out vec3 worn;
      void main() {
        vec3 to = eye - from.xyz; float facing = dot(normalize(to), way.xyz), tangent = colour.w;
        float inside = smoothstep(-0.1, 1.0, facing) * 0.25 + smoothstep(1.0 / sqrt(1.0 + tangent * tangent * 4.0), 1.0, facing);
        float size = (min(from.w, 0.2) * 2.2 + 0.12) * (0.8 + 1.6 * inside); where = corner; worn = colour.rgb / max(tangent * tangent, 1e-4) * inside;
        worn = normalize(colour.rgb + 1e-5) * min(1.4, sqrt(max(worn.r, max(worn.g, worn.b))) * 0.1);
        gl_Position = toWindow * vec4(from.xyz + (across * corner.x + above * corner.y) * size + normalize(to) * 0.1, 1.0);
      }`, `#version 300 es
      precision mediump float; in vec2 where; flat in vec3 worn; out vec4 seen;
      void main() { float r = length(where); if (r > 1.0) discard; float core = exp(-r * r * 22.0) * 1.3 + pow(1.0 - r, 3.0) * 0.32; seen = vec4(worn * core + vec3(core * 0.35) * worn, 1.0); }`);
    this.haloAt = bind(this.halo, ["toWindow", "eye", "across", "above"]);
    // A picture on a screen: its own light, seen from the front.
    this.sheet = program(`#version 300 es
      layout(location = 0) in vec2 corner; uniform mat4 toWindow; uniform mat4 place; uniform vec4 part; out vec2 at;
      void main() { at = vec2(mix(part.x, part.z, corner.x), mix(part.w, part.y, corner.y)); gl_Position = toWindow * place * vec4(corner.x - 0.5, -0.04, corner.y, 1.0); }`,
      `#version 300 es
      precision mediump float; in vec2 at; uniform sampler2D picture; uniform float bright; uniform bool high; out vec4 seen; void main() { vec3 c = texture(picture, at).rgb; seen = vec4(high ? pow(c, vec3(2.2)) * bright * 1.6 : c * bright, 1.0); }`);
    this.sheetAt = bind(this.sheet, ["toWindow", "place", "part", "picture", "bright", "high"]);
    // What the lit rig is drawn into first: numbers beyond white, brought down to a window's range as a camera
    // would, by how bright the whole picture is, with a little glow round what is brightest.
    this.high = !!(gl.getExtension("EXT_color_buffer_float") || gl.getExtension("EXT_color_buffer_half_float"));
    this.film = null;
    const over = `#version 300 es
      out vec2 at; void main() { at = vec2(gl_VertexID == 1 ? 2.0 : 0.0, gl_VertexID == 2 ? 2.0 : 0.0); gl_Position = vec4(at * 2.0 - 1.0, 0.0, 1.0); }`;
    this.blur = program(over, `#version 300 es
      precision highp float; in vec2 at; uniform sampler2D from; uniform vec2 step; uniform float least; out vec4 seen;
      void main() { vec3 sum = vec3(0.0); float all = 0.0; for (int n = -6; n <= 6; n += 1) { float w = exp(-float(n * n) / 14.0); vec3 c = texture(from, at + step * float(n)).rgb; sum += max(c - least, 0.0) * w; all += w; } seen = vec4(min(sum / all, vec3(40.0)), 1.0); }`);
    this.blurAt = bind(this.blur, ["from", "step", "least"]);
    this.tone = program(over, `#version 300 es
      precision highp float; in vec2 at; uniform sampler2D from; uniform sampler2D glow; uniform float exposure; uniform float most; out vec4 seen;
      void main() {
        vec3 c = texture(from, at).rgb, mean = textureLod(from, vec2(0.5), 12.0).rgb;
        float whole = dot(mean, vec3(0.2126, 0.7152, 0.0722)), stop = exposure * clamp(0.11 / max(whole, 1e-4), 0.12, most);
        c = (c + texture(glow, at).rgb * 0.16) * stop;
        c = clamp(c * (2.51 * c + 0.03) / (c * (2.43 * c + 0.59) + 0.14), 0.0, 1.0);
        vec2 off = at - 0.5; c *= 1.0 - dot(off, off) * 0.35;
        float grain = fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453);
        seen = vec4(pow(c, vec3(1.0 / 2.2)) + (grain - 0.5) / 255.0, 1.0);
      }`);
    this.toneAt = bind(this.tone, ["from", "glow", "exposure", "most"]);
    this.square = gl.createVertexArray();
    gl.bindVertexArray(this.square);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, Float32Array.of(0, 0, 1, 0, 1, 1, 0, 0, 1, 1, 0, 1), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    gl.bindVertexArray(null);
    // A beam in haze: a cone, drawn from inside and out and added to what is behind it. Brightest where the
    // line of sight goes through its middle, thinning with the distance from the lens as light does.
    this.beam = program(`#version 300 es
      layout(location = 0) in vec3 ring; layout(location = 2) in vec4 from; layout(location = 3) in vec4 way; layout(location = 4) in vec4 colour;
      uniform mat4 toWindow; uniform vec3 eye; out vec3 at; flat out vec3 lens; flat out vec4 axis; flat out vec4 worn; flat out float wide;
      void main() {
        vec3 w = way.xyz, side = normalize(abs(w.z) < 0.9 ? cross(w, vec3(0, 0, 1)) : cross(w, vec3(1, 0, 0))), other = cross(w, side);
        float along = ring.z * way.w, reach = from.w + along * colour.w;
        at = from.xyz + w * along + (side * ring.x + other * ring.y) * reach; lens = from.xyz; axis = vec4(w, from.w); worn = vec4(colour.rgb, way.w); wide = colour.w;
        gl_Position = toWindow * vec4(at, 1.0);
      }`, `#version 300 es
      precision highp float; in vec3 at; flat in vec3 lens; flat in vec4 axis; flat in vec4 worn; flat in float wide; uniform vec3 eye; uniform vec3 sight; uniform float haze; uniform bool high; out vec4 seen;
      void main() {
        vec3 look = sight == vec3(0.0) ? normalize(at - eye) : sight;
        // Where the line of sight passes nearest to the beam's own middle line, and how near that is of its width there.
        vec3 w = axis.xyz, off = at - lens; float lw = dot(look, w), square = max(1.0 - lw * lw, 1e-4);
        float t = (dot(off, w) * lw - dot(off, look)) / square;
        vec3 near = off + look * t; float along = clamp(dot(near, w), 0.0, worn.a), reach = axis.w + along * wide;
        float miss = length(near - w * dot(near, w)) / max(reach, 1e-3), across = max(0.0, 1.0 - miss * miss);
        float thick = 2.0 * reach * across / max(sqrt(square), 0.12);    // metres of lit haze looked through
        float here = clamp(dot(off, w), 0.0, worn.a), fade = 1.0 - smoothstep(worn.a * 0.8, worn.a, here) * 0.35;
        vec3 light = worn.rgb * haze * across * thick / max(reach * reach, 0.004) * fade;
        seen = vec4(high ? light : 1.0 - exp(-light), 1.0) * 0.5;    // the far and the near side of the cone each give half
      }`);
    this.beamAt = bind(this.beam, ["toWindow", "eye", "sight", "haze", "high"]);
    this.beamArray = gl.createVertexArray();
    this.beamBuffer = gl.createBuffer();
    const cone = [], sides = 28;
    for (let n = 0; n < sides; n += 1) {
      const a = n * 2 * Math.PI / sides, b = (n + 1) * 2 * Math.PI / sides, p = [Math.cos(a), Math.sin(a)], q = [Math.cos(b), Math.sin(b)];
      cone.push(...p, 0, ...q, 0, ...q, 1, ...p, 0, ...q, 1, ...p, 1);
    }
    this.coneCount = cone.length / 3;
    gl.bindVertexArray(this.beamArray);
    const coneBuffer = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, coneBuffer);
    gl.bufferData(gl.ARRAY_BUFFER, Float32Array.from(cone), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 12, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.beamBuffer);
    for (let slot = 2; slot <= 4; slot += 1) { gl.enableVertexAttribArray(slot); gl.vertexAttribPointer(slot, 4, gl.FLOAT, false, 48, (slot - 2) * 16); gl.vertexAttribDivisor(slot, 1); }
    this.haloArray = gl.createVertexArray();
    gl.bindVertexArray(this.haloArray);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, Float32Array.of(-1, -1, 1, -1, 1, 1, -1, -1, 1, 1, -1, 1), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.beamBuffer);
    for (let slot = 2; slot <= 4; slot += 1) { gl.enableVertexAttribArray(slot); gl.vertexAttribPointer(slot, 4, gl.FLOAT, false, 48, (slot - 2) * 16); gl.vertexAttribDivisor(slot, 1); }
    gl.bindVertexArray(null);
    this.lampPicture = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, this.lampPicture);
    for (const [what, how] of [[gl.TEXTURE_MIN_FILTER, gl.NEAREST], [gl.TEXTURE_MAG_FILTER, gl.NEAREST], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, what, how);
    if (this.look) this.setLook(this.look);
    if (this.pictures) this.setPictures(this.pictures);
    this.line = program(`#version 300 es
      layout(location = 0) in vec3 at; layout(location = 1) in vec4 colour; uniform mat4 toWindow; out vec4 worn;
      void main() { worn = colour; gl_Position = toWindow * vec4(at, 1.0); }`,
      `#version 300 es
      precision mediump float; in vec4 worn; out vec4 seen; void main() { seen = vec4(worn.rgb * worn.a, worn.a); }`);
    this.lineAt = bind(this.line, ["toWindow"]);
    this.lineBuffer = gl.createBuffer();
    this.lineArray = gl.createVertexArray();
    gl.bindVertexArray(this.lineArray);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.lineBuffer);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 28, 0);
    gl.enableVertexAttribArray(1);
    gl.vertexAttribPointer(1, 4, gl.FLOAT, false, 28, 12);
    gl.bindVertexArray(null);
    this.target = null;
  }

  // ---------------------------------------------------------------- what there is to draw

  static bytes(text) {
    const raw = atob(text);
    const out = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i += 1) out[i] = raw.charCodeAt(i);
    return out;
  }

  // A shape as the core packs it: { low, size, wide, points, colours, triangles }, the last three in base64.
  setShape(key, given) {
    const gl = this.gl;
    const old = this.shapes.get(key);
    if (old) { gl.deleteVertexArray(old.array); for (const buffer of old.buffers) gl.deleteBuffer(buffer); }
    const array = gl.createVertexArray();
    const buffers = [0, 1, 2, 3].map(() => gl.createBuffer());
    const triangles = Stage3D.bytes(given.triangles);
    gl.bindVertexArray(array);
    gl.bindBuffer(gl.ARRAY_BUFFER, buffers[0]);
    gl.bufferData(gl.ARRAY_BUFFER, Stage3D.bytes(given.points), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 3, gl.UNSIGNED_SHORT, true, 6, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, buffers[1]);
    gl.bufferData(gl.ARRAY_BUFFER, Stage3D.bytes(given.colours), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(1);
    gl.vertexAttribPointer(1, 4, gl.UNSIGNED_BYTE, true, 4, 0);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, buffers[2]);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, triangles, gl.STATIC_DRAW);
    gl.bindBuffer(gl.ARRAY_BUFFER, buffers[3]);
    for (let slot = 2; slot <= 7; slot += 1) {
      gl.enableVertexAttribArray(slot);
      gl.vertexAttribPointer(slot, 4, gl.FLOAT, false, 96, (slot - 2) * 16);
      gl.vertexAttribDivisor(slot, 1);
    }
    gl.bindVertexArray(null);
    this.shapes.set(key, { given, array, buffers, count: triangles.length / (given.wide / 8), type: given.wide === 32 ? gl.UNSIGNED_INT : gl.UNSIGNED_SHORT,
      low: given.low, size: given.size });
  }

  // A plain shape of our own: corners as shares of the box, faces as corner numbers, one colour (0 to 1).
  setPlain(key, corners, faces, colour, low = [-0.5, -0.5, -0.5], size = [1, 1, 1]) {
    const text = (array) => { let out = ""; for (const byte of new Uint8Array(array.buffer)) out += String.fromCharCode(byte); return btoa(out); };
    this.setShape(key, { low, size, wide: 16, points: text(Uint16Array.from(corners.flat(), (share) => Math.round(share * 65535))),
      colours: text(Uint8Array.from(corners.flatMap(() => [...colour.map((part) => Math.round(part * 255)), 0]))), triangles: text(Uint16Array.from(faces.flat())) });
  }

  // The line a wall `width` long takes when it bends by `degrees` in all (above 0 its ends come forward, toward -Y): places
  // along it, each { x, y, turn } (turn: how far the wall has turned there, in radians), its middle at 0, 0.
  static arc(width, degrees, steps) {
    const bend = degrees * Math.PI / 180, out = [];
    for (let n = 0; n <= steps; n += 1) {
      const share = n / steps - 0.5, turn = share * bend;
      out.push(Math.abs(bend) < 1e-4 ? { x: share * width, y: 0, turn: 0 } : { x: width / bend * Math.sin(turn), y: -width / bend * (1 - Math.cos(turn)), turn });
    }
    return out;
  }

  // A curved wall as a shape: `width` along its surface, standing on its place, looking along -Y.
  setArc(key, width, height, degrees, colour) {
    const steps = Math.max(2, Math.ceil(Math.abs(degrees) / 5)), line = Stage3D.arc(width, degrees, steps), thick = 0.03, points = [], faces = [];
    for (const { x, y, turn } of line) for (const side of [-1, 1]) for (const z of [0, height]) points.push([x + Math.sin(turn) * side * thick, y + Math.cos(turn) * side * thick, z]);
    for (let n = 0; n < steps; n += 1) { const a = n * 4, b = a + 4; for (const [p, q] of [[0, 1], [3, 2], [1, 3], [2, 0]]) faces.push([a + p, b + p, b + q], [a + p, b + q, a + q]); }
    const last = steps * 4;
    faces.push([0, 1, 3], [0, 3, 2], [last, last + 3, last + 1], [last, last + 2, last + 3]);
    const low = [0, 1, 2].map((k) => Math.min(...points.map((p) => p[k]))), high = [0, 1, 2].map((k) => Math.max(...points.map((p) => p[k]))), size = low.map((part, k) => Math.max(1e-6, high[k] - part));
    this.setPlain(key, points.map((p) => p.map((part, k) => (part - low[k]) / size[k])), faces, colour, low, size);
  }

  setBox(key, colour, low, size) {
    const corners = [0, 1, 2, 3, 4, 5, 6, 7].map((n) => [n & 1, (n >> 1) & 1, (n >> 2) & 1]);
    this.setPlain(key, corners, [[0, 2, 3], [0, 3, 1], [4, 5, 7], [4, 7, 6], [0, 1, 5], [0, 5, 4], [2, 6, 7], [2, 7, 3], [0, 4, 6], [0, 6, 2], [1, 3, 7], [1, 7, 5]], colour, low, size);
  }

  // The rig lit, instead of plainly drawn: { lamps: [{ at, way, radius, beam, field (degrees), candela, colour, far }],
  // exposure (what a lux is worth), haze, ambient }; null for plainly drawn. Things may carry `glow`, what their lenses show.
  setLook(look) {
    this.look = look;
    if (!look) return;
    const gl = this.gl, most = 200, lamps = look.lamps.slice().sort((a, b) => b.candela - a.candela).slice(0, most);
    const data = new Float32Array(3 * 4 * Math.max(1, lamps.length)), beams = new Float32Array(12 * lamps.length);
    this.lampCount = lamps.length;
    this.beamCount = 0;
    lamps.forEach((lamp, n) => {
      const strength = lamp.candela * look.exposure, half = Math.cos(lamp.field * Math.PI / 360), inner = Math.max(Math.cos(lamp.beam * Math.PI / 360 * 0.6), half + 1e-4);
      data.set([...lamp.at, half, ...lamp.way, lamp.far < 99 ? lamp.far * 1.12 + 0.6 : 200, ...lamp.colour.map((part) => part * strength), inner], n * 12);
      if (lamp.field > 95) return;    // a flood or a wall of cells: its light is seen on things, not as a beam
      const tangent = Math.tan(Math.min(lamp.field, 80) * Math.PI / 360 * 0.8), flux = strength * tangent * tangent;
      beams.set([...lamp.at, Math.max(0.02, lamp.radius), ...lamp.way, Math.min(lamp.far, 40), ...lamp.colour.map((part) => part * flux), tangent], this.beamCount * 12);
      this.beamCount += 1;
    });
    gl.bindTexture(gl.TEXTURE_2D, this.lampPicture);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA32F, 3, Math.max(1, lamps.length), 0, gl.RGBA, gl.FLOAT, data);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.beamBuffer);
    gl.bufferData(gl.ARRAY_BUFFER, beams.subarray(0, this.beamCount * 12), gl.DYNAMIC_DRAW);
  }

  // Pictures on screens: [{ matrix (a square a metre wide and high, standing on its place, looking along its own -Y),
  // image (anything WebGL takes), part ([left, top, right, bottom] of it), bright }].
  setPictures(pictures) {
    const gl = this.gl;
    this.pictures = pictures;
    for (const one of pictures) {
      one.texture = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, one.texture);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, one.image);
      gl.generateMipmap(gl.TEXTURE_2D);
      for (const [what, how] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, what, how);
    }
  }

  // The surfaces the lit rig is drawn into, made for the window's size: one to draw in, smoothed; the same flat; two small ones for the glow.
  _films() {
    const gl = this.gl, wide = this.canvas.width, high = this.canvas.height;
    if (this.film && this.film.wide === wide && this.film.high === high) return this.film;
    if (this.film) { for (const one of this.film.frames) gl.deleteFramebuffer(one); for (const one of this.film.pictures) gl.deleteTexture(one); for (const one of this.film.stores) gl.deleteRenderbuffer(one); }
    const film = { wide, high, frames: [], pictures: [], stores: [], small: [Math.max(1, wide >> 2), Math.max(1, high >> 2)] };
    const samples = Math.min(4, gl.getParameter(gl.MAX_SAMPLES));
    const draw = gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER, draw);
    for (const [format, where] of [[gl.RGBA16F, gl.COLOR_ATTACHMENT0], [gl.DEPTH_COMPONENT24, gl.DEPTH_ATTACHMENT]]) {
      const store = gl.createRenderbuffer();
      gl.bindRenderbuffer(gl.RENDERBUFFER, store);
      gl.renderbufferStorageMultisample(gl.RENDERBUFFER, samples, format, wide, high);
      gl.framebufferRenderbuffer(gl.FRAMEBUFFER, where, gl.RENDERBUFFER, store);
      film.stores.push(store);
    }
    film.frames.push(draw);
    const works = gl.checkFramebufferStatus(gl.FRAMEBUFFER) === gl.FRAMEBUFFER_COMPLETE;
    for (const [w, h, levels] of [[wide, high, true], [...film.small, false], [...film.small, false]]) {
      const picture = gl.createTexture(), frame = gl.createFramebuffer();
      gl.bindTexture(gl.TEXTURE_2D, picture);
      gl.texStorage2D(gl.TEXTURE_2D, levels ? Math.floor(Math.log2(Math.max(w, h))) + 1 : 1, gl.RGBA16F, w, h);
      for (const [what, how] of [[gl.TEXTURE_MIN_FILTER, levels ? gl.LINEAR_MIPMAP_LINEAR : gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, what, how);
      gl.bindFramebuffer(gl.FRAMEBUFFER, frame);
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, picture, 0);
      film.pictures.push(picture);
      film.frames.push(frame);
    }
    if (!works) { this.high = false; return null; }
    return (this.film = film);
  }

  _develop(film) {
    const gl = this.gl, [draw, flat, first, second] = film.frames, [whole, one, two] = film.pictures;
    gl.bindFramebuffer(gl.READ_FRAMEBUFFER, draw);
    gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER, flat);
    gl.blitFramebuffer(0, 0, film.wide, film.high, 0, 0, film.wide, film.high, gl.COLOR_BUFFER_BIT, gl.NEAREST);
    gl.disable(gl.DEPTH_TEST);
    gl.bindVertexArray(null);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, whole);
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.useProgram(this.blur);
    gl.uniform1i(this.blurAt.from, 0);
    gl.viewport(0, 0, ...film.small);
    for (const [frame, picture, step, least] of [[first, whole, [2.2 / film.small[0], 0], 0.9], [second, one, [0, 2.2 / film.small[1]], 0], [first, two, [6 / film.small[0], 0], 0], [second, one, [0, 6 / film.small[1]], 0]]) {
      gl.bindFramebuffer(gl.FRAMEBUFFER, frame);
      gl.bindTexture(gl.TEXTURE_2D, picture);
      gl.uniform2fv(this.blurAt.step, step);
      gl.uniform1f(this.blurAt.least, least);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    }
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.viewport(0, 0, film.wide, film.high);
    gl.useProgram(this.tone);
    gl.uniform1i(this.toneAt.from, 0);
    gl.uniform1i(this.toneAt.glow, 1);
    gl.uniform1f(this.toneAt.exposure, this.look.bright ?? 1);
    gl.uniform1f(this.toneAt.most, this.look.most ?? 2.2);    // how far a dark picture is brought up
    gl.bindTexture(gl.TEXTURE_2D, whole);
    gl.activeTexture(gl.TEXTURE1);
    gl.bindTexture(gl.TEXTURE_2D, two);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    gl.activeTexture(gl.TEXTURE0);
    gl.enable(gl.DEPTH_TEST);
  }

  _sheets() {
    if (!this.pictures || !this.pictures.length) return;
    const gl = this.gl;
    gl.useProgram(this.sheet);
    gl.uniformMatrix4fv(this.sheetAt.toWindow, false, this.matrixNow);
    gl.uniform1i(this.sheetAt.picture, 0);
    gl.uniform1i(this.sheetAt.high, this.developing ? 1 : 0);
    gl.activeTexture(gl.TEXTURE0);
    gl.enable(gl.CULL_FACE);    // from behind it is a black panel
    gl.bindVertexArray(this.square);
    for (const one of this.pictures) {
      gl.bindTexture(gl.TEXTURE_2D, one.texture);
      gl.uniformMatrix4fv(this.sheetAt.place, false, one.matrix);
      gl.uniform4fv(this.sheetAt.part, one.part || [0, 0, 1, 1]);
      gl.uniform1f(this.sheetAt.bright, one.bright ?? 1);
      gl.drawArrays(gl.TRIANGLES, 0, 6);
    }
    gl.bindVertexArray(null);
    gl.disable(gl.CULL_FACE);
  }

  _beams() {
    if (!this.look || !this.beamCount || !(this.look.haze > 0)) return;
    const gl = this.gl;
    gl.useProgram(this.beam);
    gl.uniformMatrix4fv(this.beamAt.toWindow, false, this.matrixNow);
    gl.uniform3fv(this.beamAt.eye, this.eye());
    gl.uniform3fv(this.beamAt.sight, this.flat() ? this.axes().out.map((part) => -part) : [0, 0, 0]);
    gl.uniform1f(this.beamAt.haze, this.look.haze);
    gl.uniform1i(this.beamAt.high, this.developing ? 1 : 0);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE);
    gl.depthMask(false);
    gl.bindVertexArray(this.beamArray);
    gl.drawArraysInstanced(gl.TRIANGLES, 0, this.coneCount, this.beamCount);
    if (!this.flat()) {
      const { right, up } = this.axes();
      gl.useProgram(this.halo);
      gl.uniformMatrix4fv(this.haloAt.toWindow, false, this.matrixNow);
      gl.uniform3fv(this.haloAt.eye, this.eye());
      gl.uniform3fv(this.haloAt.across, right);
      gl.uniform3fv(this.haloAt.above, up);
      gl.bindVertexArray(this.haloArray);
      gl.drawArraysInstanced(gl.TRIANGLES, 0, 6, this.beamCount);
    }
    gl.bindVertexArray(null);
    gl.depthMask(true);
    gl.disable(gl.BLEND);
  }

  // The things on stage: [{ parts: [{ shape, matrix }], tint: [r, g, b, amount], faint, front }]; a thing's place
  // in the list is its number, which `pick` answers with. `front` ones are drawn over the others in the flat views.
  setItems(items) {
    this.batches = new Map();
    items.forEach((item, index) => {
      for (const part of item.parts) {
        const key = `${item.front ? 1 : 0}${part.shape}`;
        let batch = this.batches.get(key);
        if (!batch) this.batches.set(key, batch = { shape: part.shape, front: !!item.front, rows: [] });
        batch.rows.push([part.matrix, item, index + 1]);
      }
    });
    for (const batch of this.batches.values()) batch.data = null;
  }

  // Tints and places may be changed in the items given to setItems; this takes them up.
  touch() { for (const batch of this.batches.values()) batch.data = null; }

  _fill(batch, shape) {
    const data = batch.data = new Float32Array(batch.rows.length * 24);
    const [lx, ly, lz] = shape.low, [sx, sy, sz] = shape.size;
    batch.rows.forEach(([m, item, number], n) => {
      const o = n * 24;
      for (let r = 0; r < 3; r += 1) {
        data[o + r * 4] = m[r] * sx;
        data[o + r * 4 + 1] = m[4 + r] * sy;
        data[o + r * 4 + 2] = m[8 + r] * sz;
        data[o + r * 4 + 3] = m[r] * lx + m[4 + r] * ly + m[8 + r] * lz + m[12 + r];
      }
      const tint = item.tint || [0, 0, 0, 0];
      data.set(tint, o + 12);
      data.set([(number & 255) / 255, ((number >> 8) & 255) / 255, ((number >> 16) & 255) / 255, item.faint ? 0.5 : 1], o + 16);
      if (item.glow) data.set([...item.glow, 1], o + 20);
    });
  }

  // ---------------------------------------------------------------- the view

  resize() {
    const box = this.canvas.getBoundingClientRect();
    const scale = Math.min(window.devicePixelRatio || 1, 2);
    this.width = Math.max(1, box.width);
    this.height = Math.max(1, box.height);
    const wide = Math.round(this.width * scale), high = Math.round(this.height * scale);
    if (this.canvas.width !== wide || this.canvas.height !== high) { this.canvas.width = wide; this.canvas.height = high; }
  }

  // The window's own right, up and toward the eye, as directions on stage.
  axes() {
    const { mode, yaw, pitch } = this.view;
    if (mode === "plan") return { right: [1, 0, 0], up: [0, 1, 0], out: [0, 0, 1] };
    if (mode === "front") return { right: [1, 0, 0], up: [0, 0, 1], out: [0, -1, 0] };
    if (mode === "side") return { right: [0, 1, 0], up: [0, 0, 1], out: [1, 0, 0] };
    // yaw 0 looks upstage from the house; positive goes round toward stage left.
    const y = yaw * Math.PI / 180, p = pitch * Math.PI / 180;
    const out = [Math.sin(y) * Math.cos(p), -Math.cos(y) * Math.cos(p), Math.sin(p)];
    const right = [Math.cos(y), Math.sin(y), 0];
    return { right, up: [out[1] * right[2] - out[2] * right[1], out[2] * right[0] - out[0] * right[2], out[0] * right[1] - out[1] * right[0]], out };
  }

  flat() { return this.view.mode !== "orbit"; }
  scale() { return this.view.span / this.height; }    // metres a pixel, at the view's centre

  eye() {
    const { out } = this.axes();
    const away = this.view.span / 2 / Math.tan(this.lens / 2);
    return this.view.centre.map((part, k) => part + out[k] * away);
  }

  matrix() {
    const { right, up, out } = this.axes(), { centre, span } = this.view;
    const wide = span * this.width / this.height;
    const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    if (this.flat()) {
      const deep = 2000;
      return Float32Array.of(2 * right[0] / wide, 2 * up[0] / span, -out[0] / deep, 0, 2 * right[1] / wide, 2 * up[1] / span, -out[1] / deep, 0,
        2 * right[2] / wide, 2 * up[2] / span, -out[2] / deep, 0, -2 * dot(right, centre) / wide, -2 * dot(up, centre) / span, dot(out, centre) / deep, 1);
    }
    const eye = this.eye(), lens = 1 / Math.tan(this.lens / 2), away = this.view.span / 2 * lens;
    const near = Math.max(0.05, away / 200), far = away + 1500;
    const a = lens * this.height / this.width, c = (far + near) / (near - far), d = 2 * far * near / (near - far);
    this.deep = [c, d];
    const columns = [];
    for (let k = 0; k < 3; k += 1) columns.push(a * right[k], lens * up[k], c * out[k], -out[k]);
    columns.push(-a * dot(right, eye), -lens * dot(up, eye), -c * dot(out, eye) + d, dot(out, eye));
    return Float32Array.from(columns);
  }

  // Where a place on stage is in the window, in its pixels from the top left; null behind the eye.
  project(place) {
    const m = this.matrixNow || (this.matrixNow = this.matrix());
    const w = m[3] * place[0] + m[7] * place[1] + m[11] * place[2] + m[15];
    if (w <= 1e-6) return null;
    const x = (m[0] * place[0] + m[4] * place[1] + m[8] * place[2] + m[12]) / w, y = (m[1] * place[0] + m[5] * place[1] + m[9] * place[2] + m[13]) / w;
    return [(x + 1) / 2 * this.width, (1 - y) / 2 * this.height];
  }

  // The line of sight through a pixel: from where, and which way.
  ray(x, y) {
    const { right, up, out } = this.axes(), { centre, span } = this.view;
    const across = (x / this.width - 0.5) * span * this.width / this.height, above = (0.5 - y / this.height) * span;
    const point = centre.map((part, k) => part + right[k] * across + up[k] * above);
    if (this.flat()) return { from: point.map((part, k) => part + out[k] * 1000), way: out.map((part) => -part) };
    const eye = this.eye(), way = point.map((part, k) => part - eye[k]), long = Math.hypot(...way);
    return { from: eye, way: way.map((part) => part / long) };
  }

  // Where the line of sight through a pixel meets a plane given by a point and its normal; null if it does not.
  meet(x, y, point, normal) {
    const { from, way } = this.ray(x, y);
    const toward = way[0] * normal[0] + way[1] * normal[1] + way[2] * normal[2];
    if (Math.abs(toward) < 1e-4) return null;
    const far = ((point[0] - from[0]) * normal[0] + (point[1] - from[1]) * normal[1] + (point[2] - from[2]) * normal[2]) / toward;
    return far > 0 ? from.map((part, k) => part + way[k] * far) : null;
  }

  // Shows a box of the stage whole, with some room round it.
  frame(low, high) {
    const middle = low.map((part, k) => (part + high[k]) / 2), half = low.map((part, k) => Math.max((high[k] - part) / 2, 0.25));
    this.view.centre = middle;
    if (!this.flat()) { this.view.span = Math.max(1, Math.hypot(...half) * 1.9 / Math.min(1, this.width / this.height)); return; }
    const { right, up } = this.axes();
    const wide = right.reduce((sum, part, k) => sum + Math.abs(part) * half[k], 0) * 2, high2 = up.reduce((sum, part, k) => sum + Math.abs(part) * half[k], 0) * 2;
    this.view.span = Math.max(0.5, high2 * 1.18, wide * 1.12 * this.height / this.width);
  }

  // ---------------------------------------------------------------- drawing

  _solids(picking) {    // 0 as they look, 1 in their numbers' colours, 2 in how deep they are
    const gl = this.gl;
    gl.useProgram(this.solid);
    gl.uniformMatrix4fv(this.solidAt.toWindow, false, this.matrixNow);
    gl.uniform1i(this.solidAt.picking, picking);
    gl.uniform3fv(this.solidAt.toEye, this.axes().out);
    gl.uniform1i(this.solidAt.lamps, this.look && !picking ? this.lampCount : -1);
    if (this.look) {
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, this.lampPicture);
      gl.uniform1i(this.solidAt.lampOf, 0);
      gl.uniform1f(this.solidAt.ambient, this.look.ambient);
      gl.uniform3fv(this.solidAt.eye, this.eye());
      gl.uniform1i(this.solidAt.wide, this.developing ? 1 : 0);
    }
    for (const front of [false, true]) {
      if (front && this.flat()) gl.clear(gl.DEPTH_BUFFER_BIT);
      for (const batch of this.batches.values()) {
        const shape = this.shapes.get(batch.shape);
        if (batch.front !== front || !shape || !shape.count) continue;
        gl.bindVertexArray(shape.array);
        gl.bindBuffer(gl.ARRAY_BUFFER, shape.buffers[3]);
        if (!batch.data) this._fill(batch, shape);
        gl.bufferData(gl.ARRAY_BUFFER, batch.data, gl.DYNAMIC_DRAW);
        gl.drawElementsInstanced(gl.TRIANGLES, shape.count, shape.type, 0, batch.rows.length);
      }
    }
    gl.bindVertexArray(null);
  }

  _lines(when) {    // "under" the things, "on" them where they are not hidden, "over" everything
    const gl = this.gl, over = when === "over";
    const chosen = this.lines.filter((line) => (line.when || "under") === when);
    if (!chosen.length) return;
    const data = new Float32Array(chosen.length * 14);
    chosen.forEach((line, n) => { data.set(line.from, n * 14); data.set(line.colour, n * 14 + 3); data.set(line.to, n * 14 + 7); data.set(line.colour, n * 14 + 10); });
    gl.useProgram(this.line);
    gl.uniformMatrix4fv(this.lineAt.toWindow, false, this.matrixNow);
    gl.bindVertexArray(this.lineArray);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.lineBuffer);
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.DYNAMIC_DRAW);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    if (over) gl.disable(gl.DEPTH_TEST);
    gl.depthMask(false);
    gl.drawArrays(gl.LINES, 0, chosen.length * 2);
    gl.depthMask(true);
    gl.enable(gl.DEPTH_TEST);
    gl.disable(gl.BLEND);
    gl.bindVertexArray(null);
  }

  draw() {
    if (this.lost) return;
    const gl = this.gl;
    this.resize();
    this.matrixNow = this.matrix();
    const film = this.look && this.high ? this._films() : null;
    this.developing = !!film;
    gl.bindFramebuffer(gl.FRAMEBUFFER, film ? film.frames[0] : null);
    gl.viewport(0, 0, this.canvas.width, this.canvas.height);
    gl.disable(gl.SCISSOR_TEST);
    gl.enable(gl.DEPTH_TEST);
    gl.clearColor(...this.background, 1);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    this._lines("under");
    this._solids(0);
    this._sheets();
    this._lines("on");
    this._beams();
    if (film) this._develop(film);
    this._lines("over");
  }

  // What is at a pixel, or three each way round it, so that a thin pipe need not be hit exactly: the nearest to it
  // that something was drawn in, as three bytes; null where there is nothing. `how` as _solids has it.
  _glimpse(x, y, how) {
    if (this.lost || x < 0 || y < 0 || x >= this.width || y >= this.height) return null;
    const gl = this.gl, wide = this.canvas.width, high = this.canvas.height;
    if (!this.target || this.target.wide !== wide || this.target.high !== high) {
      if (this.target) { gl.deleteFramebuffer(this.target.frame); gl.deleteTexture(this.target.colour); gl.deleteRenderbuffer(this.target.depth); }
      const frame = gl.createFramebuffer(), colour = gl.createTexture(), depth = gl.createRenderbuffer();
      gl.bindTexture(gl.TEXTURE_2D, colour);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, wide, high, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
      gl.bindRenderbuffer(gl.RENDERBUFFER, depth);
      gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT24, wide, high);
      gl.bindFramebuffer(gl.FRAMEBUFFER, frame);
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, colour, 0);
      gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, depth);
      this.target = { frame, colour, depth, wide, high };
    }
    const scale = wide / this.width, reach = 3, side = reach * 2 + 1;
    const px = Math.round(x * scale) - reach, py = Math.round((this.height - y) * scale) - reach;
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.target.frame);
    gl.viewport(0, 0, wide, high);
    gl.enable(gl.SCISSOR_TEST);
    gl.scissor(px, py, side, side);
    gl.enable(gl.DEPTH_TEST);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    this.matrixNow = this.matrix();
    this._solids(how);
    const seen = new Uint8Array(side * side * 4);
    gl.readPixels(px, py, side, side, gl.RGBA, gl.UNSIGNED_BYTE, seen);
    gl.disable(gl.SCISSOR_TEST);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    let best = null, near = Infinity;
    for (let row = 0; row < side; row += 1) {
      for (let column = 0; column < side; column += 1) {
        const at = (row * side + column) * 4, number = seen[at] + (seen[at + 1] << 8) + (seen[at + 2] << 16);
        const away = Math.hypot(row - reach, column - reach);
        if (number && away < near) { near = away; best = number; }
      }
    }
    return best;
  }

  // Which of the items is at a pixel: its place in the list, or -1.
  pick(x, y) { return (this._glimpse(x, y, 1) || 0) - 1; }

  // In perspective: where on stage the thing is that is seen at a pixel; null where there is none.
  surface(x, y) {
    const deep = this.flat() ? null : this._glimpse(x, y, 2);
    if (!deep) return null;
    const [c, d] = this.deep, far = d / (deep / 16777215 * 2 - 1 + c), { from, way } = this.ray(x, y), { out } = this.axes();
    const straight = -(way[0] * out[0] + way[1] * out[1] + way[2] * out[2]);
    return far > 0 && straight > 0 ? from.map((part, k) => part + way[k] * far / straight) : null;
  }

  // What a lux is worth, for a camera to have these lamps well exposed: by the brighter ones of those that land on something.
  static exposureOf(lamps) {
    const lux = lamps.filter((lamp) => lamp.far < 99).map((lamp) => lamp.candela / Math.max(4, lamp.far * lamp.far)).sort((a, b) => a - b);
    return lux.length ? 1.5 / Math.max(1, lux[Math.floor(lux.length * 0.8)]) : 0.001;
  }

  dispose() {
    const lose = this.gl.getExtension("WEBGL_lose_context");
    if (lose) lose.loseContext();
  }
}
