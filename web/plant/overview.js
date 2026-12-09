import {showConnection, watchStatus} from "../status.js";
import {renderPulse} from "./pulse.js";

const $ = id => document.getElementById(id);
const subjects = [
  {id: "SICK_GTE6_Left", title: "Left sensor", kind: "sensor"},
  {id: "SICK_GTE6_Right", title: "Right sensor", kind: "sensor"},
  {id: "drive", title: "Rollers", kind: "drive"},
  ...Array.from({length: 6}, (_, index) => ({
    id: `valve-${index + 1}`, title: `Valve ${index + 1}`, kind: "valve",
    channel: index + 1, symbol: `GVL_IO.bSetNozzleOn${index + 1}`,
  })),
];

const lists = {sensor: $("sensor-list"), drive: $("drive-list"), valve: $("valve-list")};
const buttonViews = new Map();
const demoValues = new Map();
let config = {sensors: {}};
let snapshot = {state: "starting", plc_signals: []};
let mode = "live";
let selected = subjects[0];
let view = null;
const driveControls = $("drive-controls");
const driveRpm = $("drive-rpm");
const driveReverse = $("drive-reverse");
const driveStart = $("drive-start");
const driveStop = $("drive-stop");
const driveResult = $("drive-result");
let driveCommand = null;
let stopQueued = false;

const plantTabs = [$("model-tab"), $("measurements-tab")];
function activateTab(active) {
  for (const tab of plantTabs) {
    const isActive = tab === active;
    tab.setAttribute("aria-selected", isActive);
    tab.tabIndex = isActive ? 0 : -1;
    $(tab.getAttribute("aria-controls")).hidden = !isActive;
  }
  render();
}
for (const [index, tab] of plantTabs.entries()) {
  tab.addEventListener("click", () => activateTab(tab));
  tab.addEventListener("keydown", event => {
    const target = {
      ArrowLeft: plantTabs[(index + plantTabs.length - 1) % plantTabs.length],
      ArrowRight: plantTabs[(index + 1) % plantTabs.length],
      Home: plantTabs[0],
      End: plantTabs.at(-1),
    }[event.key];
    if (!target) return;
    event.preventDefault();
    activateTab(target);
    target.focus();
  });
}

for (const subject of subjects) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "component-button";
  if (subject.kind === "valve") {
    const icon = document.createElement("i");
    icon.className = "valve-icon";
    icon.setAttribute("aria-hidden", "true");
    button.append(icon);
  }
  const name = document.createElement("span");
  name.className = "component-label";
  name.textContent = subject.title;
  const value = document.createElement("span");
  value.className = "component-state";
  button.append(name, value);
  button.addEventListener("click", () => select(subject.id));
  lists[subject.kind].append(button);
  buttonViews.set(subject.id, {button, value});
}

function select(id) {
  const subject = subjects.find(part => part.id === id);
  if (subject) {
    selected = subject;
    render();
  }
}

function booleanState(subject, active, symbol) {
  if (subject.kind === "sensor") {
    return {active, symbol, state: active ? "blocked" : "clear", label: active ? "Blocked" : "Clear"};
  }
  const label = subject.kind === "drive" ? (active ? "Moving" : "Stopped") : (active ? "On" : "Off");
  return {active, symbol, state: active ? "active" : "inactive", label};
}

function readBoolean(signals, symbol, direction = "input") {
  const reading = signals.get(symbol);
  if (reading?.direction === direction && typeof reading.value === "boolean" && !reading.error) {
    return reading.value;
  }
}

function driveFaults(signals) {
  const faults = [];
  for (const channel of [1, 2]) {
    const symbol = `GVL_STEPPER.bChannel${channel}Error`;
    if (readBoolean(signals, symbol) !== true) continue;
    const code = signals.get(`GVL_STEPPER.nChannel${channel}ErrorId`)?.value;
    const number = Number.isInteger(code) && code > 0 ? ` (0x${code.toString(16).toUpperCase()})` : "";
    faults.push({symbol, label: `Motor ${channel} fault${number}`});
  }
  return faults;
}

function driveState(signals, faults) {
  if (faults.length) {
    return {symbol: faults.map(fault => fault.symbol).join(" · "),
      state: "fault", label: faults.map(fault => fault.label).join(" · ")};
  }
  const configured = "GVL_STEPPER.bConfigured";
  if (readBoolean(signals, configured) === false) {
    return {symbol: configured, state: "unknown", label: "Not commissioned"};
  }
  const symbol = "GVL_STEPPER.bRunRequest";
  const requested = readBoolean(signals, symbol);
  if (requested === undefined) return {symbol, state: "unknown", label: "Run command unavailable"};
  return {symbol, state: requested ? "active" : "inactive", active: requested,
    label: requested ? "Run requested" : "Run command off"};
}

function subjectState(subject, signals, faults) {
  if (mode === "demo") return booleanState(subject, demoValues.get(subject.id) === true);
  if (subject.kind === "drive") return driveState(signals, faults);
  const sensor = config.sensors[subject.id];
  const symbol = subject.symbol ?? sensor?.symbol;
  if (!symbol || (subject.kind === "sensor" && typeof sensor?.blockedWhen !== "boolean")) {
    return {state: "unknown", label: "Not mapped"};
  }
  const value = readBoolean(signals, symbol, subject.kind === "valve" ? "output" : "input");
  if (value === undefined) {
    return {symbol, state: "unknown", label: "Unavailable"};
  }
  return booleanState(subject, subject.kind === "sensor" ? value === sensor.blockedWhen : value, symbol);
}

function renderDriveControls(signals) {
  const applied = signals.get("GVL_STEPPER.fAppliedVelocity");
  const speedStatus = $("drive-applied");
  speedStatus.hidden = mode !== "live" || typeof applied?.value !== "number" || Boolean(applied.error);
  if (!speedStatus.hidden) speedStatus.textContent = `Last applied setpoint ${applied.value} rpm`;

  const localControls = snapshot.operator === true && snapshot.stepper_control === true;
  driveControls.hidden = mode !== "live" || !localControls;
  $("drive-controls-link").hidden = mode !== "live" || snapshot.operator !== false;
  $("mode-demo").disabled = driveCommand !== null;
  if (driveControls.hidden) return;

  const rpm = driveRpm.valueAsNumber;
  $("drive-rpm-value").value = `${rpm} rpm`;
  $("drive-direction").textContent = driveReverse.checked ? "Reverse" : "Forward";
  const ready = readBoolean(signals, "GVL_STEPPER.bBothReady");
  const configured = readBoolean(signals, "GVL_STEPPER.bConfigured");
  const stopped = readBoolean(signals, "GVL_STEPPER.bBothStopped");
  const runRequested = readBoolean(signals, "GVL_STEPPER.bRunRequest");
  driveStart.disabled = driveCommand !== null || snapshot.state !== "online" || rpm < 1
    || configured !== true || ready !== true || stopped !== true || runRequested !== false;
  driveStop.disabled = driveCommand === "stop" || stopQueued;
}

async function sendDriveCommand(command) {
  driveCommand = command.action;
  driveResult.textContent = command.action === "start" ? "Requesting start…" : "Requesting stop…";
  driveResult.classList.remove("point-fault");
  render();
  try {
    const response = await fetch("/api/stepper", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(command),
      signal: AbortSignal.timeout(20000),
    });
    const reply = await response.json();
    if (!response.ok) throw new Error(reply.error || `Request failed (${response.status})`);
    if (reply.readback !== (command.action === "start")) {
      throw new Error(reply.readback_error || "The PLC did not confirm the command.");
    }
    driveResult.textContent = command.action === "start" ? "Start request accepted." : "Stop request accepted.";
  } catch (error) {
    driveResult.textContent = error.name === "TimeoutError" || error instanceof TypeError
      ? "Command outcome unknown. Check the drive status." : error.message;
    driveResult.classList.add("point-fault");
  } finally {
    driveCommand = null;
    if (stopQueued) {
      stopQueued = false;
      void sendDriveCommand({action: "stop"});
    } else {
      render();
    }
  }
}

driveRpm.addEventListener("input", render);
driveReverse.addEventListener("change", render);
driveControls.addEventListener("submit", event => {
  event.preventDefault();
  if (driveControls.hidden || driveStart.disabled) return;
  void sendDriveCommand({action: "start", rpm: driveRpm.valueAsNumber, reverse: driveReverse.checked});
});
driveStop.addEventListener("click", () => {
  if (driveControls.hidden || driveStop.disabled) return;
  if (driveCommand === "start") {
    stopQueued = true;
    driveResult.textContent = "Stop queued.";
    render();
  } else {
    void sendDriveCommand({action: "stop"});
  }
});

function pressureInBar(point, direction) {
  if (point?.direction === direction && !point.error && point.engineering?.unit === "bar"
      && Number.isFinite(point.engineering.value)) return point.engineering.value;
  return null;
}

function renderMeasurements(signals, demo) {
  const actual = demo ? null : pressureInBar(signals.get("GVL_IO.iReadRegulatorFeedback"), "input");
  const setpoint = demo ? null : pressureInBar(signals.get("GVL_IO.iSetRegulatorPressure"), "output");
  $("pressure-actual").textContent = actual?.toFixed(2) ?? "—";
  $("pressure-setpoint").textContent = setpoint?.toFixed(2) ?? "—";

  const status = $("pressure-status");
  const online = snapshot.state === "online";
  const label = demo ? "Demo mode" : actual !== null ? (online ? "Live" : "Last known")
    : snapshot.state === "starting" ? "Connecting" : "Unavailable";
  if (status.textContent !== label) status.textContent = label;
  status.className = `pill ${label === "Live" ? "live" : label === "Unavailable" ? "fault" : "waiting"}`;

  const sampled = $("pressure-time");
  const hasSample = (actual !== null || setpoint !== null) && Boolean(snapshot.sampled_at);
  $("pressure-sample").hidden = !hasSample;
  if (hasSample) {
    sampled.dateTime = snapshot.sampled_at;
    sampled.textContent = new Date(snapshot.sampled_at).toLocaleTimeString();
  }
}

function render() {
  const demo = mode === "demo";
  $("mode-live").setAttribute("aria-pressed", !demo);
  $("mode-demo").setAttribute("aria-pressed", demo);
  $("plant-live").hidden = demo;
  showConnection(snapshot, $("plant-connection"), $("plant-timestamp"));
  const message = demo ? "Demo mode · Simulated signals" : snapshot.message ??
    (snapshot.state === "delayed" ? "Showing last known values" : "");
  $("plant-message").textContent = message;
  $("plant-message").hidden = !message;

  const signals = new Map((snapshot.plc_signals ?? []).map(point => [point.symbol, point]));
  const faults = driveFaults(signals);
  renderMeasurements(signals, demo);
  renderDriveControls(signals);
  renderPulse(snapshot, demo);
  const states = new Map();
  for (const subject of subjects) {
    const state = subjectState(subject, signals, faults);
    states.set(subject.id, state);
    const {button, value} = buttonViews.get(subject.id);
    button.dataset.state = state.state;
    button.setAttribute("aria-pressed", subject === selected);
    value.textContent = state.label;
  }
  const detail = states.get(selected.id);
  const stale = !demo && snapshot.state !== "online" && Boolean(snapshot.sampled_at);
  const cadNozzles = view?.nozzleNames ?? [];
  const configuredNozzles = config.nozzles;
  const mapped = Array.isArray(configuredNozzles) && configuredNozzles.length === cadNozzles.length
    && cadNozzles.every(name => configuredNozzles.includes(name));
  const nozzleOrder = mapped ? configuredNozzles : cadNozzles;
  const nozzle = selected.kind === "valve" ? nozzleOrder[selected.channel - 1] : null;
  const nozzleNumber = nozzle?.split("_").at(-1);
  $("nozzle-mapping-note").hidden = !cadNozzles.length || mapped;
  $("detail-heading").textContent = selected.kind === "valve"
    ? `${selected.title} command${nozzleNumber ? ` · Nozzle ${nozzleNumber}` : ""}` : selected.title;
  $("detail-state").textContent = detail.label + (stale && detail.active !== undefined ? " · Last known" : "");
  $("detail-signal").textContent = demo ? "Demo input" : detail.symbol ?? "";
  const action = $("demo-action");
  action.hidden = !demo;
  if (demo) {
    action.textContent = {
      sensor: detail.active ? "Clear beam" : "Block beam",
      drive: detail.active ? "Stop rollers" : "Start rollers",
      valve: detail.active ? "Set valve off" : "Set valve on",
    }[selected.kind];
  }
  const animate = !$("model-panel").hidden && (demo || snapshot.state === "online");
  view?.show(states, selected.id, animate, nozzleOrder);
}

$("mode-live").addEventListener("click", () => {
  mode = "live";
  demoValues.clear();
  render();
});
$("mode-demo").addEventListener("click", () => {
  mode = "demo";
  render();
});
$("demo-action").addEventListener("click", () => {
  if (mode === "demo") {
    demoValues.set(selected.id, !demoValues.get(selected.id));
    render();
  }
});

async function loadConfig() {
  try {
    const response = await fetch("/plant/signals.json", {cache: "no-store"});
    if (!response.ok) throw new Error("Missing signal configuration");
    const signals = await response.json();
    config = {sensors: signals.sensors ?? {}, nozzles: signals.nozzles};
  } catch (error) {
    console.warn("Could not load plant signal configuration", error);
  }
  render();
}

async function loadView() {
  try {
    const {mountScene} = await import("/plant/scene.bundle.js");
    view = await mountScene($("plant-viewport"), select);
    $("reset-view").addEventListener("click", view.reset);
    $("reset-view").disabled = false;
    const pneumaticView = $("pneumatic-view");
    pneumaticView.addEventListener("click", view.focusPneumatics);
    pneumaticView.hidden = !view.nozzleNames.length;
    $("model-status").hidden = true;
    $("stage-help").hidden = false;
    render();
  } catch (error) {
    $("model-status").textContent = "3D view unavailable. Signal states are shown alongside the model.";
    console.warn("Could not load the plant model", error);
  }
}

render();
watchStatus(data => {
  snapshot = data;
  if (mode === "live") render();
});
loadConfig();
loadView();
