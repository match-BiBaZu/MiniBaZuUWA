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

function pointList(points) {
  if (points.length === 0) return element("span", "No signal mapping", "detail");
  const list = element("dl", undefined, "points");
  for (const point of points) {
    const row = element("div");
    const label = element("dt", point.name);
    const value = point.value === null ? "Unavailable" : typeof point.value === "boolean"
      ? (point.value ? "On" : "Off") : String(point.value);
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
  const signals = terminals.flatMap(terminal => terminal.signals);
  $("signal-count").textContent = online ? signals.filter(point => point.value !== null).length : "—";
  $("masters").textContent = snapshot.masters.map(master => master.net_id).join(" · ");
  $("inventory").replaceChildren(...terminals.map(terminalRow));
  $("empty").textContent = online ? "No EtherCAT terminals reported."
    : starting ? "Waiting for the first ADS sample." : "Waiting for the status source to reconnect.";
  $("empty").hidden = terminals.length > 0;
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
