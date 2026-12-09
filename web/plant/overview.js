import {showConnection, watchStatus} from "../status.js";

const $ = id => document.getElementById(id);
const subjects = [
  {id: "SICK_GTE6_Left", title: "Left sensor", kind: "sensor"},
  {id: "SICK_GTE6_Right", title: "Right sensor", kind: "sensor"},
  {id: "drive", title: "Rollers", kind: "drive"},
  ...Array.from({length: 6}, (_, index) => ({
    id: `valve-${index + 1}`, title: `Valve ${index + 1}`, kind: "valve",
    symbol: `GVL_IO.bSetNozzleOn${index + 1}`,
  })),
];

const lists = {sensor: $("sensor-list"), drive: $("drive-list"), valve: $("valve-list")};
const buttonViews = new Map();
const demoValues = new Map();
let config = {sensors: {}, motionSymbol: null};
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

function driveState(subject, signals) {
  const {motionSymbol, motionConfiguredSymbol, motionStoppedSymbol} = config;
  const pending = {symbol: motionSymbol, state: "unknown", label: "Awaiting motion feedback"};
  if (motionConfiguredSymbol) {
    const configured = readBoolean(signals, motionConfiguredSymbol);
    if (configured === false) {
      return {symbol: motionConfiguredSymbol, state: "unknown", label: "Not commissioned"};
    }
    if (configured === undefined) return pending;
  }
  const running = readBoolean(signals, motionSymbol);
  if (running === true) return booleanState(subject, true, motionSymbol);
  if (running === false && (!motionStoppedSymbol || readBoolean(signals, motionStoppedSymbol) === true)) {
    return booleanState(subject, false, motionStoppedSymbol ?? motionSymbol);
  }
  return pending;
}

function subjectState(subject, signals) {
  if (mode === "demo") return booleanState(subject, demoValues.get(subject.id) === true);
  if (subject.kind === "drive") return driveState(subject, signals);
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
  const localControls = snapshot.operator === true && snapshot.stepper_control === true;
  driveControls.hidden = mode !== "live" || !localControls;
  $("drive-controls-link").hidden = mode !== "live" || snapshot.operator !== false;
  $("mode-demo").disabled = driveCommand !== null;
  if (driveControls.hidden) return;

  const rpm = driveRpm.valueAsNumber;
  $("drive-rpm-value").value = `${rpm} rpm`;
  $("drive-direction").textContent = driveReverse.checked ? "Reverse" : "Forward";
  const applied = signals.get("GVL_STEPPER.fAppliedVelocity");
  $("drive-applied").textContent = typeof applied?.value === "number" && !applied.error
    ? `Last applied setpoint ${applied.value} rpm` : "";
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
  renderDriveControls(signals);
  const states = new Map();
  for (const subject of subjects) {
    const state = subjectState(subject, signals);
    states.set(subject.id, state);
    const {button, value} = buttonViews.get(subject.id);
    button.dataset.state = state.state;
    button.setAttribute("aria-pressed", subject === selected);
    value.textContent = state.label;
  }
  const detail = states.get(selected.id);
  const stale = !demo && snapshot.state !== "online" && Boolean(snapshot.sampled_at);
  $("detail-heading").textContent = selected.kind === "valve" ? `${selected.title} command` : selected.title;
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
  view?.show(states, selected.id, demo || snapshot.state === "online");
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
    config = {...signals, sensors: signals.sensors ?? {}};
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
