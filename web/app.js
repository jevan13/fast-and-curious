const canvas = document.querySelector("#earth");
const stage = document.querySelector("#stage");
const markers = document.querySelector("#markers");
const list = document.querySelector("#locations");
const dashboard = document.querySelector("#dashboard");
const explorer = document.querySelector("#explorer");
const status = document.querySelector("#feed-status");
const panels = ["analytics", "video", "lanes"].map(id => document.getElementById(id));
const viewer = crypto.randomUUID();
const rad = Math.PI / 180;
let cameras = [];
let token, globe, active;
let generation = 0;
let longitude = -27 * rad;
let latitude = 21 * rad;
let seq = -1;
let dragging;
let requests = Promise.resolve();

function setupEarth() {
  const gl = canvas.getContext("webgl", { alpha: true, antialias: true });
  if (!gl) throw new Error("WebGL unavailable");
  const program = gl.createProgram();
  const sources = [
    [gl.VERTEX_SHADER, "attribute vec2 p; void main(){gl_Position=vec4(p,0.,1.);}"],
    [gl.FRAGMENT_SHADER, `
      precision highp float;
      uniform vec2 center;
      uniform float radius;
      uniform vec2 view;
      uniform sampler2D earth;
      void main(){
        vec2 p = (gl_FragCoord.xy-center)/radius;
        float r = dot(p,p);
        if(r>1.) discard;
        float z=sqrt(1.-r);
        float y=p.y*cos(view.y)+z*sin(view.y);
        float front=z*cos(view.y)-p.y*sin(view.y);
        float lon=atan(p.x,front)+view.x;
        float lat=asin(clamp(y,-1.,1.));
        vec2 uv=vec2(fract(lon/6.2831853+.5),.5-lat/3.14159265);
        vec3 map=texture2D(earth,uv).rgb;
        float light=.52+.52*max(0.,dot(vec3(p,z),normalize(vec3(-.45,.75,1.15))));
        vec3 rim=vec3(.19,.52,.75)*pow(1.-z,3.);
        gl_FragColor=vec4(map*light+rim,1.);
      }`]
  ];
  for (const [type, source] of sources) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader));
    gl.attachShader(program, shader);
    gl.deleteShader(shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program));
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1,-1, 1,-1, -1,1, 1,1]), gl.STATIC_DRAW);
  const position = gl.getAttribLocation(program, "p");
  gl.enableVertexAttribArray(position);
  gl.vertexAttribPointer(position, 2, gl.FLOAT, false, 0, 0);
  const uniforms = Object.fromEntries(["center", "radius", "view"].map(key => [key, gl.getUniformLocation(program, key)]));
  const texture = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, texture);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array([30,82,115,255]));
  const image = new Image();
  image.onload = () => {
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, image);
    draw();
  };
  image.src = "/earth.jpg";
  return (width, height, radius) => {
    const scale = Math.min(devicePixelRatio, 2);
    const w = Math.round(width * scale), h = Math.round(height * scale);
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    gl.viewport(0, 0, w, h);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.uniform2f(uniforms.center, w / 2, h / 2);
    gl.uniform1f(uniforms.radius, radius * scale);
    gl.uniform2f(uniforms.view, longitude, latitude);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  };
}

function draw() {
  if (!globe || explorer.hidden) return;
  const {width, height} = canvas.getBoundingClientRect();
  if (!width || !height) return;
  const radius = Math.min(width, height) * .44;
  globe(width, height, radius);
  const visiblePins = [];
  for (const camera of cameras) {
    const lat = camera.lat * rad, lon = camera.lon * rad - longitude;
    const front = Math.cos(lat) * Math.cos(lon);
    const z = front * Math.cos(latitude) + Math.sin(lat) * Math.sin(latitude);
    camera.pin.hidden = z < .14;
    if (!camera.pin.hidden) {
      const x = width / 2 + radius * Math.cos(lat) * Math.sin(lon);
      const y = height / 2 - radius * (Math.sin(lat) * Math.cos(latitude) - front * Math.sin(latitude));
      visiblePins.push({pin: camera.pin, x, y, width: camera.pin.offsetWidth});
    }
  }
  const placedPins = [];
  for (const point of visiblePins.sort((a, b) => a.y - b.y)) {
    let top = point.y;
    for (const other of placedPins) {
      if (Math.abs(point.x - other.x) < (point.width + other.width) / 2 + 5) {
        top = Math.max(top, other.top + 32);
      }
    }
    point.pin.style.left = `${point.x}px`;
    point.pin.style.top = `${top}px`;
    placedPins.push({...point, top});
  }
}

function rotate(x, y) {
  longitude = (longitude + x) % (2 * Math.PI);
  latitude = Math.max(-1.48, Math.min(1.48, latitude + y));
  draw();
}
canvas.addEventListener("pointerdown", e => {
  dragging = [e.clientX, e.clientY];
  canvas.setPointerCapture(e.pointerId);
});
canvas.addEventListener("pointermove", e => {
  if (!dragging) return;
  rotate((dragging[0] - e.clientX) * .006, (e.clientY - dragging[1]) * .006);
  dragging = [e.clientX, e.clientY];
});
for (const event of ["pointerup", "pointercancel", "lostpointercapture"]) {
  canvas.addEventListener(event, () => { dragging = null; });
}
canvas.addEventListener("keydown", e => {
  const delta = {ArrowLeft: [-.15,0], ArrowRight: [.15,0], ArrowUp: [0,.15], ArrowDown: [0,-.15]}[e.key];
  if (delta) { e.preventDefault(); rotate(...delta); }
});
new ResizeObserver(draw).observe(stage);

async function api(action, fields={}) {
  const response = await fetch("/api/" + action, {
    method: "POST", headers: {"Content-Type":"application/json"},
    body: JSON.stringify({viewer, token, ...fields})
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.status);
  return result;
}

async function update(camera, current) {
  if (current !== generation) return;
  try {
    const state = await api("state", {seq});
    if (current !== generation) return;
    seq = state.seq;
    status.textContent = state.status || "Live feed";
    if (state.images) {
      state.images.forEach((image, index) => { panels[index].src = "data:image/jpeg;base64," + image; });
    } else if (!state.has_images) {
      panels.forEach(panel => panel.removeAttribute("src"));
    }
  } catch (error) {
    if (current === generation) status.textContent = error.message;
  }
  if (current === generation) setTimeout(() => update(camera, current), 220);
}

function route() {
  const camera = cameras.find(item => item.id === location.hash.slice(1));
  if (camera?.id === active?.id) return;
  active = camera;
  const current = ++generation;
  explorer.hidden = Boolean(camera);
  dashboard.hidden = !camera;
  seq = -1;
  if (camera) {
    document.querySelector("#camera-title").textContent = camera.city + ", " + camera.country;
    document.querySelector("#camera-road").textContent = camera.road;
    const provider = document.querySelector("#provider");
    provider.href = camera.provider_url;
    provider.textContent = camera.provider;
    document.querySelector("#scale-note").textContent = camera.distance_note;
    status.textContent = "Connecting to camera…";
    panels.forEach(panel => panel.removeAttribute("src"));
  } else {
    draw();
  }
  requests = requests.catch(() => {}).then(async () => {
    if (current !== generation) return;
    try {
      await api("select", {camera: camera?.id ?? null});
      if (camera && current === generation) update(camera, current);
      else if (current === generation) keepSession(current);
    } catch (error) {
      if (current === generation) status.textContent = error.message;
    }
  });
}

async function keepSession(current) {
  if (current !== generation) return;
  try {
    await api("state");
    setTimeout(() => keepSession(current), 3000);
  } catch {
    // The previous viewing session has already ended.
  }
}

function choose(camera) { location.hash = camera.id; }

window.addEventListener("hashchange", route);
window.addEventListener("pagehide", () => {
  if (token) navigator.sendBeacon("/api/close", new Blob([JSON.stringify({viewer,token})], {type:"application/json"}));
});
window.addEventListener("pageshow", event => {
  if (event.persisted) { active = undefined; route(); }
});
try {
  const info = await (await fetch("/api/cameras")).json();
  ({cameras, token} = info);
  const ranking = info.ranking;
  const scores = new Map((ranking?.cameras ?? []).map(row => [row.id, row.tracks]));
  if (ranking) {
    cameras.sort((a, b) => (scores.get(b.id) ?? -1) - (scores.get(a.id) ?? -1));
    const note = document.querySelector("#ranking-note");
    const sampledAt = new Date(ranking.sampled_at).toLocaleString([], {
      dateStyle: "medium", timeStyle: "short"
    });
    note.textContent = `Sorted by confirmed on-road tracks in a ${ranking.sample_seconds}s sample. Measured ${sampledAt}.`;
    note.hidden = false;
  }
  let scoreRank = 0;
  let previousScore;
  for (const [index, camera] of cameras.entries()) {
    const pin = document.createElement("button");
    pin.className = "pin";
    pin.textContent = camera.city;
    pin.setAttribute("aria-label", "Open " + camera.city + " camera");
    pin.addEventListener("click", () => choose(camera));
    markers.append(pin);
    camera.pin = pin;
    const row = document.createElement("button");
    row.className = "location";
    const name = document.createElement("strong");
    name.textContent = camera.city;
    const country = document.createElement("span");
    country.textContent = camera.country;
    const location = document.createElement("span");
    location.className = "location-name";
    location.append(name, country);
    row.append(location);
    if (ranking) {
      const score = scores.get(camera.id);
      if (score != null && score !== previousScore) scoreRank = index + 1;
      previousScore = score;
      const stat = document.createElement("span");
      stat.className = "location-score";
      stat.textContent = score == null ? "Unranked" : `#${scoreRank} · ${score} ${score === 1 ? "track" : "tracks"}`;
      row.append(stat);
    }
    row.addEventListener("click", () => choose(camera));
    list.append(row);
  }
  try { globe = setupEarth(); }
  catch { document.querySelector("#explorer-status").textContent = "Globe unavailable. Choose a camera from the list."; }
  route();
  draw();
} catch (error) {
  document.querySelector("#explorer-status").textContent = error.message;
}

