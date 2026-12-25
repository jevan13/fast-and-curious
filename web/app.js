const canvas = document.querySelector("#earth");
const stage = document.querySelector("#stage");
const markers = document.querySelector("#markers");
const list = document.querySelector("#locations");
const dashboard = document.querySelector("#dashboard");
const explorer = document.querySelector("#explorer");
const status = document.querySelector("#feed-status");
const panels = ["video", "lanes"].map(id => document.getElementById(id));
const viewer = crypto.randomUUID();
const rad = Math.PI / 180;
const POLL_INTERVAL_MS = 220;
const FRAME_TIMEOUT_MS = 15000;
const START_LONGITUDE = 109 * rad;
const START_LATITUDE = 12 * rad;
const summary = document.querySelector("#analytics");
const details = document.querySelector("#details");
const legend = document.querySelector(".legend");
const connectionTitle = document.querySelector("#connection-title");
const connectionMessage = document.querySelector("#connection-message");
const cameraSelect = document.querySelector("#camera-select");
const frameAge = document.querySelector("#frame-age");
cameraSelect.addEventListener("change", () => {
  const camera = cameras.find(item => item.id === cameraSelect.value);
  if (camera) choose(camera);
});
let cameras = [];
let token, globe, active;
let generation = 0;
let longitude = START_LONGITUDE;
let latitude = START_LATITUDE;
let seq = -1;
let dragging;
let requests = Promise.resolve();
let connectedAt = 0;
let lastFrameAt = 0;
const connection = document.querySelector("#connection");
const retry = document.querySelector("#retry");
const recalibrate = document.querySelector("#recalibrate");
const calibrationDialog = document.querySelector("#calibration-dialog");
const calibrationEditor = document.querySelector("#calibration-editor");
const calibrationFields = document.querySelector("#calibration-fields");
const calibrationMessage = document.querySelector("#calibration-message");
const calibrationApply = document.querySelector("#calibration-apply");
const calibrationCancel = document.querySelector("#calibration-cancel");
let calibrationDraft, calibrationDrag, calibrationBounds;
let calibrationBusy = false, calibrationSaving = false;

function svgElement(tag, attributes) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  return node;
}

function drawCalibration() {
  const layer = calibrationEditor.querySelector("g");
  layer.replaceChildren();
  Object.entries(calibrationDraft.regions).forEach(([direction, points], index) => {
    const color = ["#ffb524", "#56d2f3"][index % 2];
    layer.append(svgElement("polygon", {points: points.map(p => p.join(",")).join(" "),
      stroke: color, "stroke-width": 2, fill: color, "fill-opacity": .14}));
    points.forEach(([cx, cy], corner) => {
      const handle = svgElement("circle", {cx, cy, r: 9, fill: color, tabindex: 0,
        "data-direction": direction, "data-corner": corner,
        role: "button", "aria-label": `${calibrationDraft.direction_labels[direction] || direction}, corner ${corner + 1}. Use arrow keys to move.`});
      const label = svgElement("text", {x: cx, y: cy});
      label.textContent = corner + 1;
      layer.append(handle, label);
    });
  });
}

function moveCalibrationCorner(direction, corner, x, y) {
  const [left, top, width, height] = calibrationBounds;
  calibrationDraft.regions[direction][corner] = [
    Math.round(Math.max(left + 10, Math.min(left + width - 10, x)) * 100) / 100,
    Math.round(Math.max(top + 10, Math.min(top + height - 10, y)) * 100) / 100,
  ];
  drawCalibration();
}

calibrationEditor.addEventListener("pointerdown", event => {
  if (calibrationSaving || !event.target.matches("circle")) return;
  event.preventDefault();
  calibrationDrag = [event.target.dataset.direction, Number(event.target.dataset.corner)];
  calibrationEditor.setPointerCapture(event.pointerId);
});
calibrationEditor.addEventListener("pointermove", event => {
  if (!calibrationDrag) return;
  const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(calibrationEditor.getScreenCTM().inverse());
  moveCalibrationCorner(...calibrationDrag, point.x, point.y);
});
for (const name of ["pointerup", "pointercancel", "lostpointercapture"]) {
  calibrationEditor.addEventListener(name, () => { calibrationDrag = undefined; });
}
calibrationEditor.addEventListener("keydown", event => {
  const delta = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]}[event.key];
  if (!delta || calibrationSaving || !event.target.matches("circle")) return;
  event.preventDefault();
  const {direction, corner} = event.target.dataset;
  const [x, y] = calibrationDraft.regions[direction][Number(corner)];
  moveCalibrationCorner(direction, Number(corner), x + delta[0] * (event.shiftKey ? 10 : 1), y + delta[1] * (event.shiftKey ? 10 : 1));
  [...calibrationEditor.querySelectorAll("circle")].find(e => e.dataset.direction === direction && e.dataset.corner === corner)?.focus();
});

recalibrate.addEventListener("click", async () => {
  if (!active || calibrationBusy) return;
  const current = generation, camera = active;
  calibrationBusy = true;
  recalibrate.disabled = true;
  calibrationApply.disabled = true;
  calibrationMessage.textContent = "Loading the current camera image…";
  calibrationEditor.replaceChildren();
  calibrationFields.replaceChildren();
  calibrationDialog.showModal();
  try {
    const draft = await api("calibration", {camera: camera.id});
    if (current !== generation || !calibrationDialog.open) return;
    calibrationDraft = draft;
    const points = Object.values(draft.regions).flat();
    const x = Math.max(-710, Math.min(-20, ...points.map(p => p[0] - 20)));
    const y = Math.max(-470, Math.min(-20, ...points.map(p => p[1] - 20)));
    const right = Math.min(1430, Math.max(740, ...points.map(p => p[0] + 20)));
    const bottom = Math.min(950, Math.max(500, ...points.map(p => p[1] + 20)));
    calibrationBounds = [x, y, right - x, bottom - y];
    calibrationEditor.setAttribute("viewBox", calibrationBounds.join(" "));
    calibrationEditor.append(svgElement("image", {href: "data:image/jpeg;base64," + draft.image, width: 720, height: 480}), svgElement("g", {}));
    drawCalibration();
    Object.entries(draft.lane_counts).forEach(([direction, count], index) => {
      const label = element("label", (draft.direction_labels[direction] || direction) + " · lanes");
      label.style.color = ["#ffb524", "#56d2f3"][index % 2];
      const select = document.createElement("select");
      select.setAttribute("aria-label", `${draft.direction_labels[direction] || direction} lane count`);
      for (let n = 1; n <= 6; n++) { const option = element("option", String(n)); option.value = n; select.append(option); }
      select.value = count;
      select.onchange = () => { draft.lane_counts[direction] = Number(select.value); };
      label.append(select); calibrationFields.append(label);
    });
    const leftLabel = element("label", "Left side of lane map");
    const leftSelect = document.createElement("select");
    leftSelect.setAttribute("aria-label", "Left side of lane map");
    for (const direction of Object.keys(draft.regions)) {
      const option = element("option", draft.direction_labels[direction] || direction);
      option.value = direction; leftSelect.append(option);
    }
    leftSelect.value = draft.left_direction;
    leftSelect.onchange = () => { draft.left_direction = leftSelect.value; };
    leftLabel.append(leftSelect); calibrationFields.append(leftLabel);
    calibrationMessage.textContent = "Check the outlines, then apply to refresh this camera’s calibration.";
    calibrationApply.disabled = false;
  } catch (error) {
    if (current === generation) calibrationMessage.textContent = error.message;
  } finally {
    calibrationBusy = false;
  }
});
calibrationCancel.addEventListener("click", () => calibrationDialog.close());
calibrationDialog.addEventListener("cancel", event => { if (calibrationSaving) event.preventDefault(); });
calibrationDialog.addEventListener("close", () => {
  if (!calibrationDialog.open) { calibrationDraft = undefined; calibrationDrag = undefined; }
});
document.querySelector("#calibration-form").addEventListener("submit", async event => {
  event.preventDefault();
  if (!active || !calibrationDraft || calibrationBusy) return;
  const camera = active, current = generation;
  calibrationBusy = calibrationSaving = true;
  calibrationApply.disabled = calibrationCancel.disabled = true;
  calibrationFields.querySelectorAll("select").forEach(e => { e.disabled = true; });
  calibrationMessage.textContent = "Checking and saving calibration…";
  try {
    const {frame_id, regions, lane_counts, left_direction} = calibrationDraft;
    const result = await api("recalibrate", {camera: camera.id,
      calibration: {frame_id, regions, lane_counts, left_direction}});
    if (current !== generation) return;
    camera.distance_note = result.distance_note;
    document.querySelector("#scale-note").textContent = result.distance_note;
    calibrationDialog.close();
    seq = -1;
    connectedAt = Date.now(); lastFrameAt = 0;
    renderStats(); panels.forEach(panel => panel.removeAttribute("src"));
    connectionState("connecting", "Calibration saved", "Restarting this camera’s tracking and lane analytics.");
    update(camera, ++generation);
  } catch (error) {
    if (current === generation) calibrationMessage.textContent = error.message;
  } finally {
    calibrationBusy = calibrationSaving = false;
    calibrationApply.disabled = !calibrationDraft;
    calibrationCancel.disabled = false;
    calibrationFields.querySelectorAll("select").forEach(e => { e.disabled = false; });
  }
});

function connectionState(kind, title, message = "") {
  status.textContent = title;
  status.dataset.kind = kind;
  connection.hidden = kind === "live";
  connectionTitle.textContent = title;
  connectionMessage.textContent = message;
  retry.hidden = !["error", "waiting"].includes(kind);
  const empty = summary.querySelector(":scope > .empty-state");
  if (empty && !panels[0].hasAttribute("src")) {
    empty.textContent = kind === "error" ? "Analytics unavailable until the camera reconnects"
      : "Waiting for camera frames";
  }
}

retry.addEventListener("click", () => {
  if (!active) return;
  active = undefined;
  route();
});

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
        float light=.32+.79*max(0.,dot(vec3(p,z),normalize(vec3(-.45,.85,.95))));

        vec3 rim=vec3(1.,.58,.16)*(.42+.4*p.y)*pow(1.-z,8.)
                 +vec3(1.,.83,.43)*pow(1.-z,24.);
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
  const radius = Math.min(width * .43, height * .406);
  stage.style.setProperty("--size", `${radius * 2}px`);
  globe(width, height, radius);
  const visiblePins = [];
  for (const camera of cameras) {
    const lat = camera.lat * rad, lon = camera.lon * rad - longitude;
    const front = Math.cos(lat) * Math.cos(lon);
    const z = front * Math.cos(latitude) + Math.sin(lat) * Math.sin(latitude);
    camera.pin.hidden = z < .14;
    camera.leader.hidden = camera.pin.hidden;
    if (!camera.pin.hidden) {
      const x = width / 2 + radius * Math.cos(lat) * Math.sin(lon);
      const y = height / 2 - radius * (Math.sin(lat) * Math.cos(latitude) - front * Math.sin(latitude));
      visiblePins.push({leader: camera.leader, pin: camera.pin, x, y, width: camera.pin.offsetWidth});
    }
  }
  const placedPins = [];
  for (const point of visiblePins.sort((a, b) => a.y - b.y)) {
    const gap = Math.max(22, radius * .19);
    const right = point.x + gap + point.width < width && (point.x >= width/2 || point.x < point.width + gap);
    const left = Math.max(6, Math.min(width - point.width - 6,
      right ? point.x + gap : point.x - gap - point.width));
    const step = point.pin.offsetHeight + 10;
    // Stack close cameras in the available space above or below their location.
    const nearby = visiblePins.filter(other => Math.abs(other.x - point.x) < 20 && Math.abs(other.y - point.y) < step);
    const start = point.y - (nearby.length - 1) * step / 2;
    const positions = [start];
    for (let i = 1; i <= placedPins.length + 1; i++) {
      positions.push(start + step * i, start - step * i);
    }
    const top = positions.find(y => y >= step/2 && y <= height - 50 &&
      !placedPins.some(other => left < other.right + 6 && left + point.width + 6 > other.left &&
        Math.abs(y - other.top) < step - .01)) ?? point.y;
    const dx = left + (right ? 0 : point.width) - point.x;
    const dy = top - point.y;
    Object.assign(point.leader.style, {
      left: point.x + "px", top: point.y + "px", width: Math.hypot(dx, dy) + "px",
      transform: `rotate(${Math.atan2(dy, dx)}rad)`
    });
    point.pin.style.left = `${left}px`;
    point.pin.style.top = `${top}px`;
    placedPins.push({left, right: left + point.width, top});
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

document.querySelector("#west").onclick = () => rotate(-30 * rad, 0);
document.querySelector("#east").onclick = () => rotate(30 * rad, 0);
document.querySelector("#reset").onclick = () => {
  longitude = START_LONGITUDE;
  latitude = START_LATITUDE;
  draw();
};

function updateFrameAge() {
  if (!lastFrameAt) {
    frameAge.textContent = "Waiting for first frame";
    return;
  }
  const seconds = Math.max(0, Math.floor((Date.now() - lastFrameAt) / 1000));
  frameAge.textContent = seconds < 1 ? "Updated just now" :
    `Updated ${seconds} second${seconds === 1 ? "" : "s"} ago`;
}

function clock() {
  updateFrameAge();
  document.querySelector("#utc").textContent = new Date().toISOString().slice(11,19) + " UTC";
}
clock();
setInterval(clock, 1000);

function element(tag, text, className) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS(svg.namespaceURI, "use");
  use.setAttribute("href", "#" + name);
  svg.setAttribute("aria-hidden", "true");
  svg.append(use);
  return svg;
}

function renderStats(stats) {
  summary.replaceChildren();
  details.replaceChildren();
  if (!stats) {
    legend.hidden = true;
    summary.append(element("p", "Waiting for camera frames", "empty-state"));
    return;
  }
  legend.hidden = !stats.directions.length;
  const {Car, Motorbike} = stats.counts;
  for (const [name, value] of [["Visible vehicles", Car + Motorbike], ["Cars", Car], ["Motorbikes", Motorbike]]) {
    const row = element("div", name, "metric");
    row.append(element("strong", value));
    summary.append(row);
  }
  if (Car + Motorbike === 0) {
    summary.append(element("p", "Waiting for vehicles to be detected", "empty-state"));
  }
  if (!stats.directions.length) {
    summary.append(element("div", "Lane analytics paused. The camera view has changed or is unclear.", "direction"));
  }
  let unassigned = Car + Motorbike;
  for (const item of stats.directions) {
    const speedUnavailable = item.condition === "Speed calibration unavailable";
    const block = element("div", "", "direction");
    block.classList.toggle("away", (item.direction || item.name) === "Away from camera");
    unassigned -= item.counts.Car + item.counts.Motorbike;
    block.append(element("h3", item.name),
      element("p", `${item.counts.Car} car${item.counts.Car === 1 ? "" : "s"} / ${item.counts.Motorbike} bike${item.counts.Motorbike === 1 ? "" : "s"}`),
      element("p", `${item.passed} passed`));
    if (item.median != null) {
      block.append(element("p", `Median ${item.median} mph`));
    } else {
      block.append(element("p", speedUnavailable
        ? "Speed unavailable for this camera"
        : "Collecting speed samples", "empty-note"));
    }
    summary.append(block);
    const detail = element("section", "", "detail");
    detail.append(element("h3", item.name), element("p", item.condition));
    for (const line of item.details) {
      const text = line === "Speed bins: --" ? (speedUnavailable
        ? "Speed distribution unavailable for this camera" : "Speed distribution · collecting samples")
        : line.replace("Travel time (5m): awaiting completed trips", "Travel time · waiting for completed trips");
      detail.append(element("p", text));
    }
    details.append(detail);
  }
  if (stats.directions.length && unassigned > 0) {
    summary.append(element("p", `${unassigned} without a lane assignment`, "unassigned"));
  }
}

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
    const now = Date.now();
    if (state.images && state.seq !== seq) lastFrameAt = now;
    seq = state.seq;
    updateFrameAge();
    if (state.images) {
      renderStats(state.stats);
      state.images.forEach((image, index) => { panels[index].src = "data:image/jpeg;base64," + image; });
    } else if (!state.has_images) {
      renderStats();
      panels.forEach(panel => panel.removeAttribute("src"));
    }
    recalibrate.disabled = !state.has_images || calibrationBusy;
    if (state.has_images) {
      const age = now - (lastFrameAt || connectedAt);
      if (age > FRAME_TIMEOUT_MS) {
        connectionState("waiting", "Waiting for new frames",
          "The stream has stopped updating. You can retry the connection.");
      } else {
        connectionState("live", state.status || "Live feed");
      }
    } else if (/connect/i.test(state.status || "") && !/could not|failed|error/i.test(state.status)) {
      const waiting = now - connectedAt > FRAME_TIMEOUT_MS;
      connectionState(waiting ? "waiting" : "connecting", `Connecting to ${camera.city}…`,
        waiting ? "This camera is taking longer to respond. You can retry the connection."
          : "Opening the stream and preparing vehicle tracking.");
    } else {
      connectionState("error", "Camera unavailable",
        state.status || "The camera is not sending video. Try connecting again.");
    }
  } catch (error) {
    if (current === generation) connectionState("error", "Connection interrupted", error.message);
  }
  if (current === generation) setTimeout(() => update(camera, current), POLL_INTERVAL_MS);
}

function route() {
  const camera = cameras.find(item => item.id === location.hash.slice(1));
  window.scrollTo(0, 0);
  if (camera?.id === active?.id) { draw(); return; }
  if (calibrationDialog.open) calibrationDialog.close();
  recalibrate.disabled = true;
  active = camera;
  const current = ++generation;
  explorer.hidden = Boolean(camera);
  dashboard.hidden = !camera;
  seq = -1;
  if (camera) {
    cameraSelect.value = camera.id;
    document.querySelector("#camera-title").textContent = camera.city + ", " + camera.country;
    document.querySelector("#camera-road").textContent = camera.road;
    const provider = document.querySelector("#provider");
    provider.href = camera.provider_url;
    provider.textContent = camera.provider;
    document.querySelector("#scale-note").textContent = camera.distance_note;
    renderStats();
    connectedAt = Date.now();
    lastFrameAt = 0;
    updateFrameAge();
    connectionState("connecting", `Connecting to ${camera.city}…`,
      "Opening the stream and preparing vehicle tracking.");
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
      if (current === generation) connectionState("error", "Connection interrupted", error.message);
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
  document.querySelector("#camera-count").textContent = `${cameras.length} LOCATIONS`;
  for (const camera of cameras) {
    const option = element("option", camera.city + ", " + camera.country);
    option.value = camera.id;
    cameraSelect.append(option);
    const pin = document.createElement("button");
    pin.className = "pin";
    pin.append(icon("camera"), camera.city);
    pin.setAttribute("aria-label", "Open " + camera.city + " camera");
    pin.addEventListener("click", () => choose(camera));
    camera.leader = element("span", "", "leader");
    markers.append(camera.leader, pin);
    camera.pin = pin;
    const row = document.createElement("button");
    row.className = "location";
    row.title = camera.road;
    pin.title = camera.road;
    const name = document.createElement("strong");
    name.textContent = camera.city;
    const country = document.createElement("span");
    country.textContent = camera.country;
    const location = document.createElement("span");
    location.className = "location-name";
    location.append(name, country);
    row.append(icon("camera"), location, icon("arrow"));
    let pointerOver = false, focused = false;
    const highlight = () => {
      pin.classList.toggle("highlight", pointerOver || focused);
      row.classList.toggle("highlight", pointerOver || focused);
    };
    for (const control of [pin, row]) {
      control.addEventListener("mouseenter", () => {
        pointerOver = true;
        if (control === pin) row.scrollIntoView({block: "nearest"});
        highlight();
      });
      control.addEventListener("mouseleave", () => { pointerOver = false; highlight(); });
      control.addEventListener("focus", () => { focused = true; highlight(); });
      control.addEventListener("blur", () => { focused = false; highlight(); });
      control.addEventListener("click", () => { pointerOver = false; focused = false; highlight(); });
    }
    row.addEventListener("click", () => choose(camera));
    list.append(row);
  }
  try { globe = setupEarth(); }
  catch { document.querySelector("#explorer-status").textContent = "Globe unavailable. Choose a camera from the list."; }
  route();
  document.fonts.ready.then(draw);
} catch (error) {
  document.querySelector("#explorer-status").textContent = error.message;
}

