import {watchStatus, showConnection} from "./status.js";

const $ = id => document.getElementById(id);

const stateNames = new Map([
  [1, "Init"], [2, "Pre-Operational"], [3, "Bootstrap"],
  [4, "Safe-Operational"], [8, "Operational"],
]);
const functions = new Map([
  ["EL7062", "Stepper drive"], ["EL1014", "Digital input"],
  ["EL4102", "Analog output"], ["EL3164", "Analog input"],
  ["EL2004", "Digital output"],
]);
const plcRows = new Map();

function element(tag, text, className) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  if (className) item.className = className;
  return item;
}

function hex(number) {
  return `0x${number.toString(16).padStart(2, "0")}`;
}

function operational(terminal) {
  return terminal.state === 8 && (terminal.link & 0x0f) === 0;
}

function valueText(value, unit) {
  if (value === null) return "Unavailable";
  if (typeof value === "boolean") return value ? "On" : "Off";
  if (unit) return `${value.toFixed(2)} ${unit}`;
  return String(value);
}

function plcValueText(point) {
  return point.engineering ? valueText(point.engineering.value, point.engineering.unit) : valueText(point.value);
}

function pointList(points) {
  if (points.length === 0) return element("span", "No signal mapping", "detail");
  const list = element("dl", undefined, "points");
  for (const point of points) {
    const row = element("div");
    const label = element("dt", point.name);
    const value = valueText(point.value);
    const reading = element("dd", value + (point.unit ? ` ${point.unit}` : ""),
      point.value === null ? "point-fault" : "point-value");
    if (point.error) reading.title = point.error;
    row.append(label, reading);
    list.append(row);
  }
  return list;
}

function terminalRow(terminal) {
  const row = element("tr");
  row.append(element("td", terminal.address));
  const model = element("td");
  model.append(element("span", terminal.model || hex(terminal.product), "model"));
  if (functions.has(terminal.model)) model.append(element("span", functions.get(terminal.model), "detail"));
  row.append(model);
  const bus = element("td");
  const linkOk = (terminal.link & 0x0f) === 0;
  const alError = (terminal.state & 0xf0) !== 0;
  const busState = stateNames.get(terminal.state & 0x0f) || hex(terminal.state);
  const tone = operational(terminal) ? "live" : alError || !linkOk ? "fault" : "waiting";
  bus.append(element("span", busState, `pill ${tone}`));
  const details = [linkOk ? "Link OK" : `Link ${hex(terminal.link)}`];
  if (alError) details.push(`AL status ${hex(terminal.state)}`);
  bus.append(element("span", details.join(" · "), "detail"));
  row.append(bus);
  const signals = element("td");
  signals.append(pointList(terminal.signals));
  row.append(signals);
  return row;
}

function outputForm(point) {
  const form = element("form", undefined, "output-form");
  const input = element(point.type === "bool" ? "select" : "input");
  const unit = point.engineering?.unit === "bar" ? "bar" : null;
  const max = unit ? point.engineering.max : 32767;
  input.required = true;
  input.setAttribute("aria-label", `New value for ${point.name}${unit ? " in bar" : ""}`);
  if (point.type === "bool") {
    for (const [value, label] of [["", "Choose"], ["false", "Off"], ["true", "On"]]) {
      const option = element("option", label);
      option.value = value;
      input.append(option);
    }
  } else {
    input.type = "number";
    input.min = unit ? 0 : -32768;
    input.max = max;
    input.step = unit ? .01 : 1;
    input.placeholder = unit ? "bar" : "Raw INT";
  }
  const button = element("button", "Apply");
  button.type = "submit";
  const toggle = point.type === "bool" ? element("button", "Toggle", "output-toggle") : null;
  if (toggle) {
    toggle.type = "button";
    toggle.setAttribute("aria-label", `Toggle ${point.name}`);
    toggle.addEventListener("click", () => write({toggle: true}));
  }
  const result = element("p", "", "detail output-result");
  result.setAttribute("role", "status");
  form.append(input);
  if (unit) form.append(element("span", unit, "detail"));
  form.append(button);

  const state = {available: false, busy: false};
  function syncButtons() {
    button.disabled = !state.available || state.busy;
    if (toggle) toggle.disabled = button.disabled;
  }
  async function write(command) {
    if (!state.available || state.busy) return;
    state.busy = true;
    syncButtons();
    result.textContent = "Writing…";
    result.classList.remove("point-fault");
    try {
      const response = await fetch("/api/output", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({symbol: point.symbol, ...command, ...(unit ? {unit} : {})}),
        signal: AbortSignal.timeout(12000),
      });
      const reply = await response.json();
      if (!response.ok) throw new Error(reply.error || `Write failed (${response.status})`);
      if (reply.readback_error) {
        result.textContent = `Write accepted. Readback unavailable: ${reply.readback_error}`;
      } else if (reply.readback === (reply.written ?? command.value)) {
        result.textContent = `Read back ${valueText(reply.readback, reply.unit)}.`;
      } else {
        result.textContent = `Write accepted. PLC now reports ${valueText(reply.readback, reply.unit)}.`;
      }
    } catch (error) {
      result.textContent = error.name === "TimeoutError" || error instanceof TypeError
        ? "Write outcome unknown. Check the PLC value." : error.message;
      result.classList.add("point-fault");
    } finally {
      state.busy = false;
      syncButtons();
    }
  }
  form.addEventListener("submit", event => {
    event.preventDefault();
    if (form.reportValidity()) {
      write({value: point.type === "bool" ? input.value === "true" : input.valueAsNumber});
    }
  });
  return {form, toggle, result, unit, max, setAvailable(value) { state.available = value; syncButtons(); }};
}

function plcRow(point) {
  const row = element("tr");
  const label = element("td");
  label.append(element("span", point.name, "model"), element("span", point.symbol, "detail"));
  const valueCell = element("td");
  const value = element("div", undefined, "plc-value");
  const current = element("span", "Unavailable", "point-value");
  const feedback = point.symbol === "GVL_IO.iSetRegulatorPressure" ? element("span", "", "detail") : null;
  value.append(current);
  if (feedback) value.append(feedback);
  valueCell.append(value);
  row.append(label, valueCell);
  const action = point.direction === "output" ? element("td") : null;
  if (action) {
    action.hidden = true;
    row.append(action);
  }
  return {row, value, current, feedback, action, controls: null};
}

function renderPlc(snapshot) {
  const signals = snapshot.plc_signals || [];
  const regulatorFeedback = signals.find(point => point.symbol === "GVL_IO.iReadRegulatorFeedback");
  const operator = snapshot.operator === true;
  $("plc-panel").hidden = signals.length === 0;
  $("plc-mode").textContent = operator ? "Local controls" : "Live status. Controls open on ROSmini or the camera laptop.";
  $("control-link").hidden = operator;
  $("actions-column").hidden = !operator;

  for (const point of signals) {
    let cells = plcRows.get(point.symbol);
    if (!cells) {
      cells = plcRow(point);
      plcRows.set(point.symbol, cells);
      $(point.direction === "output" ? "plc-outputs" : "plc-inputs").append(cells.row);
    }
    cells.current.textContent = plcValueText(point);
    if (cells.feedback) {
      cells.feedback.textContent = regulatorFeedback ? `Feedback ${plcValueText(regulatorFeedback)}` : "";
    }
    cells.current.title = point.error || (point.engineering && point.value !== null ? `PLC raw value ${point.value}` : "");
    cells.current.classList.toggle("point-fault", point.value === null);
    if (cells.action) {
      cells.action.hidden = !operator;
      const unit = point.engineering?.unit === "bar" ? "bar" : null;
      const max = unit ? point.engineering.max : 32767;
      if (operator && (!cells.controls || cells.controls.unit !== unit || cells.controls.max !== max)) {
        cells.controls?.toggle?.remove();
        cells.controls = outputForm(point);
        cells.action.replaceChildren(cells.controls.form, cells.controls.result);
        if (cells.controls.toggle) cells.value.append(cells.controls.toggle);
      }
      if (cells.controls?.toggle) cells.controls.toggle.hidden = !operator;
      cells.controls?.setAvailable(operator && snapshot.state === "online" && point.value !== null && !point.manual_locked);
    }
  }
  if (signals.length > 0) {
    const active = new Set(signals.map(point => point.symbol));
    for (const [symbol, cells] of plcRows) {
      if (!active.has(symbol)) {
        cells.row.remove();
        plcRows.delete(symbol);
      }
    }
  }
}

function render(snapshot) {
  const online = snapshot.state === "online";
  const starting = snapshot.state === "starting";
  showConnection(snapshot, $("connection"), $("timestamp"));
  $("message").hidden = !snapshot.message;
  $("message").textContent = snapshot.message || "";

  const terminals = snapshot.masters.flatMap(master => master.terminals);
  const hasSample = online || Boolean(snapshot.sampled_at);
  $("terminal-count").textContent = hasSample ? terminals.length : "—";
  $("operational-count").textContent = hasSample ? terminals.filter(operational).length : "—";
  const signals = [...terminals.flatMap(terminal => terminal.signals), ...(snapshot.plc_signals || [])];
  $("signal-count").textContent = hasSample ? signals.filter(point => point.value !== null).length : "—";
  $("masters").textContent = snapshot.masters.map(master => master.net_id).join(" · ");
  $("inventory").replaceChildren(...terminals.map(terminalRow));
  $("empty").textContent = online ? "No EtherCAT terminals reported."
    : starting ? "Waiting for the first ADS sample." : "Waiting for the status source to reconnect.";
  $("empty").hidden = terminals.length > 0;
  renderPlc(snapshot);
}

watchStatus(render);
