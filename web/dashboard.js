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

function valueText(value) {
  if (value === null) return "Unavailable";
  if (typeof value === "boolean") return value ? "On" : "Off";
  return String(value);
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
  input.required = true;
  input.setAttribute("aria-label", `New value for ${point.name}`);
  if (point.type === "bool") {
    for (const [value, label] of [["", "Choose"], ["false", "Off"], ["true", "On"]]) {
      const option = element("option", label);
      option.value = value;
      input.append(option);
    }
  } else {
    input.type = "number";
    input.min = -32768;
    input.max = 32767;
    input.step = 1;
    input.placeholder = "Raw INT";
  }
  const button = element("button", "Apply");
  button.type = "submit";
  const result = element("p", "", "detail output-result");
  result.setAttribute("role", "status");
  form.append(input, button);

  const state = {available: false, busy: false};
  function syncButton() {
    button.disabled = !state.available || state.busy;
  }
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (!state.available || state.busy || !form.reportValidity()) return;
    const value = point.type === "bool" ? input.value === "true" : input.valueAsNumber;
    state.busy = true;
    syncButton();
    result.textContent = "Writing…";
    result.classList.remove("point-fault");
    try {
      const response = await fetch("/api/output", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({symbol: point.symbol, value}),
        signal: AbortSignal.timeout(12000),
      });
      const reply = await response.json();
      if (!response.ok) throw new Error(reply.error || `Write failed (${response.status})`);
      if (reply.readback_error) {
        result.textContent = `Write accepted. Readback unavailable: ${reply.readback_error}`;
      } else if (reply.readback === value) {
        result.textContent = `Read back ${valueText(reply.readback)}.`;
      } else {
        result.textContent = `Write accepted. PLC now reports ${valueText(reply.readback)}.`;
      }
    } catch (error) {
      result.textContent = error.name === "TimeoutError" || error instanceof TypeError
        ? "Write outcome unknown. Check the PLC value." : error.message;
      result.classList.add("point-fault");
    } finally {
      state.busy = false;
      syncButton();
    }
  });
  return {form, result, setAvailable(value) { state.available = value; syncButton(); }};
}

function plcRow(point) {
  const row = element("tr");
  const label = element("td");
  label.append(element("span", point.name, "model"), element("span", point.symbol, "detail"));
  const current = element("td", "Unavailable", "point-value");
  row.append(label, current);
  const action = point.direction === "output" ? element("td") : null;
  if (action) {
    action.hidden = true;
    row.append(action);
  }
  return {row, current, action, controls: null};
}

function renderPlc(snapshot) {
  const signals = snapshot.plc_signals || [];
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
    cells.current.textContent = valueText(point.value);
    cells.current.title = point.error || "";
    cells.current.classList.toggle("point-fault", point.value === null);
    if (cells.action) {
      cells.action.hidden = !operator;
      if (operator && cells.controls === null) {
        cells.controls = outputForm(point);
        cells.action.append(cells.controls.form, cells.controls.result);
      }
      cells.controls?.setAvailable(operator && point.value !== null);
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
  const label = online ? "Connected" : starting ? "Connecting" : "Unavailable";
  if ($("connection").textContent !== label) $("connection").textContent = label;
  $("connection").className = `pill ${online ? "live" : starting ? "waiting" : "fault"}`;
  $("message").hidden = !snapshot.message;
  $("message").textContent = snapshot.message || "";

  const timestamp = $("timestamp");
  timestamp.dateTime = snapshot.sampled_at || "";
  timestamp.textContent = snapshot.sampled_at
    ? `Updated ${new Date(snapshot.sampled_at).toLocaleTimeString()}` : "";

  const terminals = snapshot.masters.flatMap(master => master.terminals);
  $("terminal-count").textContent = online ? terminals.length : "—";
  $("operational-count").textContent = online ? terminals.filter(operational).length : "—";
  const signals = [...terminals.flatMap(terminal => terminal.signals), ...(snapshot.plc_signals || [])];
  $("signal-count").textContent = online ? signals.filter(point => point.value !== null).length : "—";
  $("masters").textContent = snapshot.masters.map(master => master.net_id).join(" · ");
  $("inventory").replaceChildren(...terminals.map(terminalRow));
  $("empty").textContent = online ? "No EtherCAT terminals reported."
    : starting ? "Waiting for the first ADS sample." : "Waiting for the status source to reconnect.";
  $("empty").hidden = terminals.length > 0;
  renderPlc(snapshot);
}

async function update() {
  try {
    const response = await fetch("/api/status", {cache: "no-store", signal: AbortSignal.timeout(5000)});
    render(await response.json());
  } catch {
    render({state: "unavailable", masters: [], message: "The dashboard could not fetch I/O status."});
  } finally {
    setTimeout(update, 2000);
  }
}

update();
