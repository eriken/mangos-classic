// Reads the game client's pictures (BLP) and models (M2, as in 1.12.1) and draws a dressed character.
// The server hands the files over as they are; panel_art.py says which ones and what goes where.

const files = new Map();
function file(name) {
  if (!files.has(name)) files.set(name, fetch("/art?file=" + encodeURIComponent(name)).then(r => {
    if (!r.ok) throw new Error(`${name}: ${r.status}`);
    return r.arrayBuffer();
  }));
  return files.get(name);
}

// ---- pictures ----

function pixels(buffer) {
  const b = new DataView(buffer), bytes = new Uint8Array(buffer);
  if (b.getUint32(0, true) !== 0x32504c42) throw new Error("not a BLP2 picture");
  const encoding = bytes[8], alphaBits = bytes[9], alphaKind = bytes[10];
  const width = b.getUint32(12, true), height = b.getUint32(16, true), at = b.getUint32(20, true), n = width * height;
  const out = new ImageData(width, height), px = out.data;
  if (encoding === 1) {  // a palette of 256 colours, then the alpha
    for (let i = 0; i < n; i++) {
      const c = 148 + bytes[at + i] * 4, a = at + n;
      px[i * 4] = bytes[c + 2]; px[i * 4 + 1] = bytes[c + 1]; px[i * 4 + 2] = bytes[c];
      px[i * 4 + 3] = alphaBits === 8 ? bytes[a + i] : alphaBits === 4 ? (bytes[a + (i >> 1)] >> (i & 1) * 4 & 15) * 17
        : alphaBits === 1 ? (bytes[a + (i >> 3)] >> (i & 7) & 1) * 255 : 255;
    }
  } else if (encoding === 2) {  // S3TC: blocks of 4x4
    const kind = alphaBits > 1 ? (alphaKind === 7 ? 5 : 3) : 1, size = kind === 1 ? 8 : 16, colour = new Uint8Array(16), alpha = new Uint8Array(8);
    let o = at;
    for (let y = 0; y < height; y += 4) for (let x = 0; x < width; x += 4, o += size) {
      const c = o + size - 8, c0 = b.getUint16(c, true), c1 = b.getUint16(c + 2, true), bits = b.getUint32(c + 4, true);
      [c0, c1].forEach((v, i) => { colour[i * 4] = (v >> 11) * 255 / 31; colour[i * 4 + 1] = (v >> 5 & 63) * 255 / 63; colour[i * 4 + 2] = (v & 31) * 255 / 31; colour[i * 4 + 3] = 255; });
      const four = kind !== 1 || c0 > c1;
      for (let i = 0; i < 3; i++) {
        colour[8 + i] = four ? (2 * colour[i] + colour[4 + i]) / 3 : (colour[i] + colour[4 + i]) / 2;
        colour[12 + i] = four ? (colour[i] + 2 * colour[4 + i]) / 3 : 0;
      }
      colour[11] = 255; colour[15] = four || !alphaBits ? 255 : 0;
      if (kind === 5) {
        const a0 = alpha[0] = bytes[o], a1 = alpha[1] = bytes[o + 1];
        for (let i = 1; i < 7; i++) alpha[i + 1] = a0 > a1 ? ((7 - i) * a0 + i * a1) / 7 : i < 5 ? ((5 - i) * a0 + i * a1) / 5 : i === 5 ? 0 : 255;
      }
      for (let i = 0; i < 16; i++) {
        const px_x = x + (i & 3), px_y = y + (i >> 2);
        if (px_x >= width || px_y >= height) continue;
        const p = (px_y * width + px_x) * 4, from = (bits >>> i * 2 & 3) * 4;
        px[p] = colour[from]; px[p + 1] = colour[from + 1]; px[p + 2] = colour[from + 2]; px[p + 3] = colour[from + 3];
        if (kind === 3) px[p + 3] = (bytes[o + (i >> 1)] >> (i & 1) * 4 & 15) * 17;
        if (kind === 5) {
          const bit = i * 3, word = bytes[o + 2 + (bit >> 3)] | (bytes[o + 3 + (bit >> 3)] || 0) << 8;
          px[p + 3] = alpha[word >> (bit & 7) & 7];
        }
      }
    }
  } else if (encoding === 3) {
    for (let i = 0; i < n * 4; i += 4) { px[i] = bytes[at + i + 2]; px[i + 1] = bytes[at + i + 1]; px[i + 2] = bytes[at + i]; px[i + 3] = alphaBits ? bytes[at + i + 3] : 255; }
  } else throw new Error("unknown kind of BLP picture");
  return out;
}
const picture = async name => pixels(await file(name));

// Nothing is ever read back from a canvas (toDataURL, getImageData): Firefox answers that with made-up
// stripes when it protects against fingerprinting. Pictures are put together as plain pixels instead.

/** Copies b onto a at x, y, at most w by h of it, as far as it is opaque. */
function lay(a, b, x, y, w = b.width, h = b.height) {
  w = Math.min(w, b.width, a.width - x); h = Math.min(h, b.height, a.height - y);
  for (let row = 0; row < h; row++) for (let col = 0; col < w; col++) {
    const from = (row * b.width + col) * 4, to = ((y + row) * a.width + x + col) * 4, part = b.data[from + 3] / 255;
    if (!part) continue;
    for (let i = 0; i < 3; i++) a.data[to + i] = b.data[from + i] * part + a.data[to + i] * (1 - part);
    a.data[to + 3] = 255 * (part + a.data[to + 3] / 255 * (1 - part));
  }
  return a;
}
function canvasOf(p) {
  const c = document.createElement("canvas");
  c.width = p.width; c.height = p.height;
  c.getContext("2d").putImageData(p, 0, 0);
  return c;
}
const pictures = new Map();
/** A picture of the client as a new canvas; null if there is none. */
export async function pictureOf(name) {
  if (!pictures.has(name)) pictures.set(name, picture(name).catch(() => null));
  const p = await pictures.get(name);
  return p && canvasOf(p);
}
/** The race's backdrop of the client's dressing room, put together from its four pieces. */
export async function backdropOf(name) {
  const parts = await Promise.all([1, 2, 3, 4].map(i => picture(`${name}${i}.blp`))), whole = new ImageData(318, 383);
  [[0, 0], [256, 0], [0, 256], [256, 256]].forEach(([x, y], i) => lay(whole, parts[i], x, y));
  return canvasOf(whole);
}
/** A talent tree's background, put together the same way. */
export async function treeBackdropOf(name) {
  const parts = await Promise.all(["TopLeft", "TopRight", "BottomLeft", "BottomRight"].map(p => picture(`Interface\\TalentFrame\\${name}-${p}.blp`))), whole = new ImageData(300, 331);
  [[0, 0], [256, 0], [0, 256], [256, 256]].forEach(([x, y], i) => lay(whole, parts[i], x, y));
  return canvasOf(whole);
}
/** The body's skin with the face, hair, underwear and clothes painted on it. */
async function painted(base, layers) {
  const [skin, ...over] = await Promise.all([picture(base), ...layers.map(l => picture(l.file).catch(() => null))]);
  over.forEach((p, i) => p && lay(skin, p, ...layers[i].at));
  return skin;
}

// ---- models ----

function model(buffer) {
  const b = new DataView(buffer), u16 = o => b.getUint16(o, true), u32 = o => b.getUint32(o, true), f32 = o => b.getFloat32(o, true);
  if (u32(0) !== 0x3032444d) throw new Error("not an M2 model");
  const list = (header, size, read) => Array.from({ length: u32(header) }, (_, i) => read(u32(header + 4) + i * size));
  const floats = (o, n) => Array.from({ length: n }, (_, i) => f32(o + i * 4));
  const track = (o, n, short) => ({
    step: u16(o) === 0, clock: b.getInt16(o + 2, true), ranges: list(o + 4, 8, p => [u32(p), u32(p + 4)]), times: list(o + 12, 4, u32),
    values: list(o + 20, short ? 2 : n * 4, p => short ? [b.getInt16(p, true) / 32767] : floats(p, n)),
  });
  const count = u32(0x44), from = u32(0x48);
  const m = {
    count, positions: new Float32Array(count * 3), normals: new Float32Array(count * 3), uvs: new Float32Array(count * 2),
    weights: new Float32Array(count * 4), bones: new Uint8Array(count * 4),
    clocks: list(0x14, 4, u32),
    actions: list(0x1c, 68, o => ({ id: u16(o), start: u32(o + 4), end: u32(o + 8) })),
    skeleton: list(0x34, 108, o => ({ key: b.getInt32(o, true), billboard: !!(u32(o + 4) & 8), parent: b.getInt16(o + 8, true),
      move: track(o + 12, 3), turn: track(o + 40, 4), scale: track(o + 68, 3), pivot: floats(o + 96, 3).map(v => v || 0) })),
    textures: list(0x5c, 16, o => ({ kind: u32(o), wrap: u32(o + 4),
      file: String.fromCharCode(...new Uint8Array(buffer, u32(o + 12), u32(o + 8))).replace(/\0.*$/s, "") })),
    points: new Map(list(0x104, 48, o => [u32(o), { bone: u32(o + 4), at: floats(o + 8, 3) }])),
  };
  for (let i = 0; i < count; i++) {
    const o = from + i * 48;
    for (let k = 0; k < 3; k++) { m.positions[i * 3 + k] = f32(o + k * 4); m.normals[i * 3 + k] = f32(o + 20 + k * 4); }
    for (let k = 0; k < 4; k++) { m.weights[i * 4 + k] = b.getUint8(o + 12 + k) / 255; m.bones[i * 4 + k] = b.getUint8(o + 16 + k); }
    m.uvs[i * 2] = f32(o + 32); m.uvs[i * 2 + 1] = f32(o + 36);
  }
  const materials = list(0x84, 4, o => ({ flags: u16(o), blend: u16(o + 2) })), textureAt = list(0x94, 2, u16), coordinates = list(0x9c, 2, u16);
  const opacityAt = list(0xa4, 2, u16), opacity = list(0x64, 28, o => track(o, 1, true)), tint = list(0x54, 56, o => track(o + 28, 1, true));
  const first = t => t?.values.length ? t.values[0][0] : 1;
  const view = u32(0x50), indices = list(view, 2, u16), triangles = list(view + 8, 2, u16);
  const sections = list(view + 24, 32, o => ({ id: u16(o), start: u16(o + 8), count: u16(o + 10) }));
  m.batches = list(view + 32, 24, o => {
    const section = sections[u16(o + 4)], layers = u16(o + 14);
    return { geoset: section.id, layer: u16(o + 12), ...materials[u16(o + 10)], texture: textureAt[u16(o + 16)], mirror: coordinates[u16(o + 18)] === 0xffff,
      opacity: first(tint[u16(o + 8)]) * (layers ? first(opacity[opacityAt[u16(o + 20)]]) : 1),
      indices: Uint16Array.from({ length: section.count }, (_, i) => indices[triangles[section.start + i]]) };
  });
  return m;
}

// ---- matrices: four columns of four ----

function times(a, b) {
  const out = new Float32Array(16);
  for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++)
    out[c * 4 + r] = a[r] * b[c * 4] + a[4 + r] * b[c * 4 + 1] + a[8 + r] * b[c * 4 + 2] + a[12 + r] * b[c * 4 + 3];
  return out;
}
const moved = (x, y, z) => new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, y, z, 1]);
const applied = (m, [x, y, z]) => [0, 1, 2].map(r => m[r] * x + m[4 + r] * y + m[8 + r] * z + m[12 + r]);

function sample(track, action, at, clock, otherwise) {
  let { times: t, values: v } = track, low = 0, high = Math.min(t.length, v.length) - 1;
  if (high < 0) return otherwise;
  if (track.clock >= 0) at = clock.lengths[track.clock] ? clock.now % clock.lengths[track.clock] : 0;
  else if (track.ranges[action]) { const r = track.ranges[action]; low = Math.min(r[0], high); high = Math.max(low, Math.min(r[1], high)); }
  if (at <= t[low]) return v[low];
  if (at >= t[high]) return v[high];
  while (high - low > 1) { const mid = low + high >> 1; t[mid] <= at ? low = mid : high = mid; }
  if (track.step) return v[low];
  const a = v[low], b = v[high], f = (at - t[low]) / (t[high] - t[low]);
  const sign = a.length === 4 && a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3] < 0 ? -1 : 1;  // the shorter way round
  return a.map((x, i) => x + (b[i] * sign - x) * f);
}

/** The bones' matrices at a moment. closed: the bones of the fingers that hold something. */
function pose(m, now, closed, facing) {
  const clock = { now, lengths: m.clocks }, stand = Math.max(0, m.actions.findIndex(a => a.id === 0)), grip = m.actions.findIndex(a => a.id === 15);
  const out = [];
  m.skeleton.forEach((bone, i) => {
    const action = closed.has(i) && grip >= 0 ? grip : stand, { start, end } = m.actions[action] ?? { start: 0, end: 0 };
    const at = start + (action === stand && end > start ? now % (end - start) : 0);
    const [tx, ty, tz] = sample(bone.move, action, at, clock, [0, 0, 0]), [sx, sy, sz] = sample(bone.scale, action, at, clock, [1, 1, 1]);
    let [x, y, z, w] = sample(bone.turn, action, at, clock, [0, 0, 0, 1]);
    const long = Math.hypot(x, y, z, w) || 1, [px, py, pz] = bone.pivot;
    x /= long; y /= long; z /= long; w /= long;
    const local = new Float32Array([
      (1 - 2 * (y * y + z * z)) * sx, 2 * (x * y + z * w) * sx, 2 * (x * z - y * w) * sx, 0,
      2 * (x * y - z * w) * sy, (1 - 2 * (x * x + z * z)) * sy, 2 * (y * z + x * w) * sy, 0,
      2 * (x * z + y * w) * sz, 2 * (y * z - x * w) * sz, (1 - 2 * (x * x + y * y)) * sz, 0,
      px + tx, py + ty, pz + tz, 1]);
    let world = bone.parent >= 0 && out[bone.parent] ? times(out[bone.parent], local) : local;
    if (bone.billboard) {  // always turned to the viewer, such as the glow of a night elf's eyes
      const c = Math.cos(facing), s = Math.sin(facing);
      world = new Float32Array([c, s, 0, 0, -s, c, 0, 0, 0, 0, 1, 0, world[12], world[13], world[14], 1]);
    }
    out.push(times(world, moved(-px, -py, -pz)));
  });
  return out;
}

const VERTEX = `attribute vec3 position, normal; attribute vec2 uv; uniform mat4 view, place, lens; uniform bool mirror; varying vec2 at; varying vec3 n;
void main() { n = normalize(mat3(view) * mat3(place) * normal); at = mirror ? vec2(n.x, -n.y) * .5 + .5 : uv; gl_Position = lens * view * place * vec4(position, 1.); }`;
const FRAGMENT = `precision mediump float; uniform sampler2D image; uniform float opacity, cut; uniform bool plain; varying vec2 at; varying vec3 n;
void main() { vec4 c = texture2D(image, at); if (c.a < cut) discard; vec3 m = normalize(n);
  float light = plain ? 1. : .5 + .62 * max(0., dot(m, normalize(vec3(-.35, .55, .85)))) + .14 * max(0., dot(m, normalize(vec3(.9, .3, -.3))));
  gl_FragColor = vec4(min(c.rgb * light, 1.), cut > 0. ? 1. : c.a * opacity); }`;

/** Draws the character on the canvas until stop() is called; drag it, or use the arrow keys, to turn it. */
export async function show(canvas, look) {
  const [bodyFile, ...things] = await Promise.all([file(look.model).then(model), ...look.attached.map(a => file(a.model).then(model).then(m => ({ ...a, m }), () => null))]);
  const body = bodyFile, gl = canvas.getContext("webgl", { antialias: true, alpha: true });
  if (!gl) throw new Error("This browser can't draw in 3D.");
  const program = gl.createProgram();
  for (const [kind, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
    const s = gl.createShader(kind);
    gl.shaderSource(s, source); gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS) && !gl.isContextLost()) throw new Error(gl.getShaderInfoLog(s));
    gl.attachShader(program, s);
  }
  gl.linkProgram(program); gl.useProgram(program);
  const uniform = Object.fromEntries(["view", "place", "lens", "mirror", "opacity", "cut", "plain"].map(n => [n, gl.getUniformLocation(program, n)]));
  const attribute = Object.fromEntries(["position", "normal", "uv"].map(n => [n, gl.getAttribLocation(program, n)]));

  const textures = new Map();
  function texture(key, wrap, make) {
    key += wrap;
    if (!textures.has(key)) textures.set(key, make().then(p => {
      const t = gl.createTexture(), whole = !(p.width & p.width - 1) && !(p.height & p.height - 1);
      gl.bindTexture(gl.TEXTURE_2D, t);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, p);
      if (whole) gl.generateMipmap(gl.TEXTURE_2D);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, whole ? gl.LINEAR_MIPMAP_LINEAR : gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, whole && wrap & 1 ? gl.REPEAT : gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, whole && wrap & 2 ? gl.REPEAT : gl.CLAMP_TO_EDGE);
      return t;
    }, () => null));  // a file the client lacks: that part is not drawn
    return textures.get(key);
  }
  const buffer = (data, kind = gl.ARRAY_BUFFER, use = gl.STATIC_DRAW) => { const b = gl.createBuffer(); gl.bindBuffer(kind, b); gl.bufferData(kind, data, use); return b; };
  async function prepared(m, given, visible) {
    const parts = await Promise.all(m.batches.filter(b => b.opacity > 0 && visible(b.geoset)).map(async b => {
      const t = m.textures[b.texture], name = t && (t.kind ? given[t.kind] : t.file);
      if (!name) return null;
      const image = await (m === body && t.kind === 1 ? texture("the body's skin", t.wrap, () => painted(name, look.layers)) : texture(name, t.wrap, () => picture(name)));
      return image && { ...b, image, elements: buffer(b.indices, gl.ELEMENT_ARRAY_BUFFER), size: b.indices.length };
    }));
    return { m, parts: parts.filter(Boolean), position: buffer(m.positions, gl.ARRAY_BUFFER, gl.DYNAMIC_DRAW), normal: buffer(m.normals, gl.ARRAY_BUFFER, gl.DYNAMIC_DRAW), uv: buffer(m.uvs) };
  }
  const geosets = new Set(look.geosets);
  const me = await prepared(body, look.textures, g => g > 1700 || geosets.has(g));
  const worn = (await Promise.all(things.filter(t => t && body.points.has(t.at)).map(async t => ({ ...await prepared(t.m, t.textures, () => true), at: body.points.get(t.at), hand: t.at }))));

  const closed = new Set();  // from each finger's first bone outwards; keys 8-12 are the right hand's, 13-17 the left's
  body.skeleton.forEach((bone, i) => {
    const held = bone.key >= 8 && bone.key <= 12 ? 1 : bone.key >= 13 && bone.key <= 17 ? 2 : 0;
    if (held && worn.some(t => t.hand === held) || closed.has(bone.parent)) closed.add(i);
  });

  const positions = new Float32Array(body.count * 3), normals = new Float32Array(body.count * 3);
  let bones = [], turn = -.35;
  function bend(now) {
    bones = pose(body, now, closed, -turn);
    for (let i = 0; i < body.count; i++) {
      const x = body.positions[i * 3], y = body.positions[i * 3 + 1], z = body.positions[i * 3 + 2], nx = body.normals[i * 3], ny = body.normals[i * 3 + 1], nz = body.normals[i * 3 + 2];
      let a = 0, b = 0, c = 0, d = 0, e = 0, f = 0;
      for (let k = 0; k < 4; k++) {
        const w = body.weights[i * 4 + k], m = w && bones[body.bones[i * 4 + k]];
        if (!m) continue;
        a += w * (m[0] * x + m[4] * y + m[8] * z + m[12]); b += w * (m[1] * x + m[5] * y + m[9] * z + m[13]); c += w * (m[2] * x + m[6] * y + m[10] * z + m[14]);
        d += w * (m[0] * nx + m[4] * ny + m[8] * nz); e += w * (m[1] * nx + m[5] * ny + m[9] * nz); f += w * (m[2] * nx + m[6] * ny + m[10] * nz);
      }
      positions[i * 3] = a; positions[i * 3 + 1] = b; positions[i * 3 + 2] = c; normals[i * 3] = d; normals[i * 3 + 1] = e; normals[i * 3 + 2] = f;
    }
  }
  bend(0);
  // Room for the body and, within reason, for what it wears and holds.
  let top = 0, wide = 0;
  for (const p of me.parts) for (const i of p.indices) { top = Math.max(top, positions[i * 3 + 2]); wide = Math.max(wide, Math.hypot(positions[i * 3], positions[i * 3 + 1])); }
  let high = top, low = 0;
  for (const t of worn) {
    const place = times(bones[t.at.bone], moved(...t.at.at));
    for (let i = 0; i < t.m.count; i++) { const z = applied(place, t.m.positions.subarray(i * 3, i * 3 + 3))[2]; high = Math.max(high, z); low = Math.min(low, z); }
  }
  high = Math.min(high, top * 1.25); low = Math.max(low, -top * .08);

  function draw() {
    const box = canvas.getBoundingClientRect(), dots = Math.min(devicePixelRatio, 2), width = Math.round(box.width * dots), height = Math.round(box.height * dots);
    if (!width || !height) return;
    if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; }
    gl.viewport(0, 0, width, height); gl.depthMask(true); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    const open = Math.tan(.24), shape = width / height, far = Math.max((high - low) * .54 / open, wide * .95 / open / shape) + wide;
    const near = .1, end = far + 20;
    gl.uniformMatrix4fv(uniform.lens, false, new Float32Array([1 / open / shape, 0, 0, 0, 0, 1 / open, 0, 0, 0, 0, (end + near) / (near - end), -1, 0, 0, 2 * end * near / (near - end), 0]));
    // The model faces +x with z up; the viewer stands at +x.
    const c = Math.cos(turn), s = Math.sin(turn);
    const view = times(new Float32Array([s, 0, c, 0, c, 0, -s, 0, 0, 1, 0, 0, 0, 0, -far, 1]), moved(0, 0, -(high + low) / 2));
    gl.uniformMatrix4fv(uniform.view, false, view);
    const still = moved(0, 0, 0), jobs = [];
    for (const p of me.parts) jobs.push([p, me, still]);
    for (const t of worn) { const place = times(bones[t.at.bone], moved(...t.at.at)); for (const p of t.parts) jobs.push([p, t, place]); }
    jobs.sort((a, b) => (a[0].blend > 1) - (b[0].blend > 1) || a[0].layer - b[0].layer);
    gl.enable(gl.DEPTH_TEST); gl.depthFunc(gl.LEQUAL);
    let last;
    for (const [p, owner, place] of jobs) {
      if (owner !== last) {
        for (const [name, size] of [["position", 3], ["normal", 3], ["uv", 2]]) { gl.bindBuffer(gl.ARRAY_BUFFER, owner[name]); gl.enableVertexAttribArray(attribute[name]); gl.vertexAttribPointer(attribute[name], size, gl.FLOAT, false, 0, 0); }
        gl.uniformMatrix4fv(uniform.place, false, place);
        last = owner;
      }
      p.flags & 4 ? gl.disable(gl.CULL_FACE) : gl.enable(gl.CULL_FACE);
      gl.depthMask(p.blend < 2 && !(p.flags & 16));
      if (p.blend < 2) gl.disable(gl.BLEND);
      else { gl.enable(gl.BLEND); p.blend === 2 ? gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA) : gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE, gl.ZERO, gl.ONE); }
      gl.uniform1i(uniform.mirror, p.mirror); gl.uniform1i(uniform.plain, p.flags & 1);
      gl.uniform1f(uniform.cut, p.blend === 1 ? .5 : 0); gl.uniform1f(uniform.opacity, p.blend === 0 ? 1 : p.opacity);
      gl.bindTexture(gl.TEXTURE_2D, p.image);
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, p.elements);
      gl.drawElements(gl.TRIANGLES, p.size, gl.UNSIGNED_SHORT, 0);
    }
  }

  const calm = matchMedia("(prefers-reduced-motion: reduce)"), began = performance.now();
  let stopped = false;
  function frame(now) {
    if (stopped) return;
    if (!canvas.isConnected) return stop();
    const box = canvas.getBoundingClientRect();
    if (box.bottom > 0 && box.top < innerHeight) {
      bend(calm.matches ? 0 : now - began);
      for (const [name, data] of [["position", positions], ["normal", normals]]) { gl.bindBuffer(gl.ARRAY_BUFFER, me[name]); gl.bufferSubData(gl.ARRAY_BUFFER, 0, data); }
      draw();
    }
    requestAnimationFrame(frame);
  }
  let grabbed = null;
  canvas.onpointerdown = e => { grabbed = e.clientX; canvas.setPointerCapture(e.pointerId); };
  canvas.onpointermove = e => { if (grabbed !== null) { turn += (e.clientX - grabbed) * .012; grabbed = e.clientX; } };
  canvas.onpointerup = canvas.onpointercancel = () => grabbed = null;
  canvas.onkeydown = e => { const way = { ArrowLeft: -1, ArrowRight: 1 }[e.key]; if (way) { turn += way * .2; e.preventDefault(); } };
  function stop() { stopped = true; gl.getExtension("WEBGL_lose_context")?.loseContext(); }
  requestAnimationFrame(frame);
  return stop;
}
