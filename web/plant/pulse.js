const $ = id => document.getElementById(id);
const form = $("pulse-form");
const duration = $("pulse-duration");
const delay = $("pulse-delay");
const source = $("pulse-input");
const edge = $("pulse-edge");
const apply = $("pulse-apply");
const fire = $("pulse-fire");
const arm = $("pulse-arm");
const cancel = $("pulse-cancel");
const result = $("pulse-result");
const camera = $("pulse-camera");
const recorder = $("pulse-recorder");
const valves = Array.from({length: 6}, (_, index) => {
  const input = document.createElement("input");
  input.type = "checkbox";
  const label = document.createElement("label");
  label.append(input, String(index + 1));
  $("pulse-valves").append(label);
  return input;
});

for (let channel = 0; channel < 8; channel++) {
  const terminal = channel < 4 ? 1002 : 1003;
  source.add(new Option(`DI ${terminal}.${channel % 4 + 1}`, String(channel + 1)));
}

const states = ["Idle", "Input armed", "Waiting for delay", "Pulse active"];
const replies = ["Accepted.", "The PLC rejected the settings.", "A pulse is active or the input is armed.",
  "Apply settings for this trigger first.", "Switch off the manual valve commands first.", "The PLC rejected the command."];
let snapshot = {};
let demoMode = false;
let edited = false;
let sending = false;
let pending = null;
let latestCommand = 0;

function draft() {
  return {duration_ms: duration.valueAsNumber, delay_ms: delay.valueAsNumber,
    valve_mask: valves.reduce((mask, input, index) => mask | (input.checked ? 1 << index : 0), 0),
    input: Number(source.value), falling: source.value !== "0" && edge.value === "falling"};
}

function feedback(message, error = false) {
  result.textContent = message;
  result.classList.toggle("point-fault", error);
}

export function renderPulse(nextSnapshot, demo) {
  snapshot = nextSnapshot;
  demoMode = demo;
  const pulse = snapshot.pulse;
  const online = snapshot.state === "online";
  $("pulse-panel").hidden = demo;
  $("pulse-applied").hidden = !pulse?.valve_mask;
  form.hidden = !pulse || snapshot.pulse_control !== true;
  $("pulse-status").textContent = pulse
    ? `${states[pulse.state]} · ${pulse.completed} completed${online ? "" : " · Last known"}`
    : online ? "Waiting for TwinCAT pulse interface." : "PLC pulse status unavailable.";
  if (pending && online && pulse?.ack_id === pending.id) {
    feedback(replies[pulse.result] ?? `PLC result ${pulse.result}.`, pulse.result !== 0);
    const settings = draft();
    if (pulse.result === 0 && pending.command.action === "configure"
        && Object.keys(settings).every(key => settings[key] === pending.command[key])) edited = false;
    pending = null;
  } else if (pending && performance.now() >= pending.until) {
    feedback("PLC confirmation unavailable. Check the pulse status.", true);
    pending = null;
  }
  if (!pulse) return;

  if (pulse.valve_mask) {
    const channels = valves.flatMap((_, index) => pulse.valve_mask & (1 << index) ? [index + 1] : []);
    const trigger = pulse.input ? `${source.options[pulse.input].text} ${pulse.falling ? "falling" : "rising"}` : "Software";
    $("pulse-applied").textContent = `${trigger} · ${pulse.duration_ms} ms pulse · ${pulse.delay_ms} ms delay · Valves ${channels.join(", ")}`;
  }
  duration.min = pulse.min_duration_ms;
  duration.max = pulse.max_duration_ms;
  delay.max = pulse.max_delay_ms;
  if (!edited) {
    duration.value = pulse.duration_ms || pulse.min_duration_ms;
    delay.value = pulse.delay_ms;
    source.value = pulse.input;
    edge.value = pulse.falling ? "falling" : "rising";
    valves.forEach((input, index) => { input.checked = Boolean(pulse.valve_mask & (1 << index)); });
  }
  const settings = draft();
  const software = settings.input === 0;
  $("pulse-camera-option").hidden = !software || !snapshot.pulse_camera_url;
  if (snapshot.pulse_camera_url) recorder.href = snapshot.pulse_camera_url;
  camera.disabled = sending;
  $("pulse-edge-field").hidden = software;
  fire.hidden = !software;
  arm.hidden = software;
  const locked = !online || sending || pulse.request_id !== pulse.ack_id;
  const ready = !locked && !pending && pulse.state === 0;
  const changed = Object.keys(settings).some(key => settings[key] !== pulse[key]);
  const softwarePreset = pulse.input === 0 && pulse.valve_mask !== 0;
  apply.disabled = !ready || !changed || !form.checkValidity() || !settings.valve_mask;
  arm.disabled = !ready || changed || !pulse.valve_mask || pulse.output_mask !== 0;
  // The PLC resolves rapid repeats. The trigger button does not track a pending fire or pulse phase.
  fire.disabled = !online || sending || Boolean(pending) || changed || !softwarePreset
    || pulse.state === 1 || (pulse.state === 0 && pulse.output_mask !== 0);
  cancel.disabled = locked || (pulse.state === 0 && !softwarePreset && pending?.command.action !== "arm");
}

async function send(command) {
  const order = ++latestCommand;
  const isTrigger = command.action === "fire";
  const recording = isTrigger && command.camera === true;
  if (isTrigger && !recording) {
    feedback("");
  } else {
    sending = true;
    feedback(recording ? "Starting IDS recording…" : "Sending to PLC…");
    renderPulse(snapshot, demoMode);
  }
  try {
    const response = await fetch("/api/pulse", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify(command), signal: AbortSignal.timeout(25000),
    });
    const reply = await response.json();
    if (!response.ok) throw new Error(reply.error || `Request failed (${response.status}).`);
    if (isTrigger) {
      if (order === latestCommand) feedback(recording
        ? "Recording started. Pressure trigger sent." : "Trigger sent.");
      return;
    }
    pending = {id: reply.request_id, command, until: performance.now() + 10000};
    feedback("Waiting for PLC confirmation…");
  } catch (error) {
    if (order === latestCommand) {
      feedback(error.name === "TimeoutError" || error instanceof TypeError
        ? "Command outcome unknown. Check the PLC pulse status." : error.message, true);
    }
  } finally {
    if (!isTrigger || recording) {
      sending = false;
      renderPulse(snapshot, demoMode);
    }
  }
}

form.addEventListener("input", event => {
  if (event.target === camera) return;
  edited = true;
  renderPulse(snapshot, demoMode);
});
form.addEventListener("submit", event => {
  event.preventDefault();
  if (!apply.disabled) void send({action: "configure", ...draft()});
});
for (const [button, action] of [[fire, "fire"], [arm, "arm"], [cancel, "cancel"]]) {
  button.addEventListener("click", () => {
    if (button.disabled) return;
    const record = action === "fire" && snapshot.pulse_camera_url && camera.checked;
    void send(record ? {action, camera: true} : {action});
  });
}
