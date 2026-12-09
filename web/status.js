export function showConnection(snapshot, badge, timestamp) {
  const online = snapshot.state === "online";
  const starting = snapshot.state === "starting";
  const delayed = snapshot.state === "delayed";
  const label = online ? "Connected" : starting ? "Connecting" : delayed ? "Update delayed" : "Unavailable";
  if (badge.textContent !== label) badge.textContent = label;
  badge.className = `pill ${online ? "live" : starting || delayed ? "waiting" : "fault"}`;
  timestamp.dateTime = snapshot.sampled_at || "";
  timestamp.textContent = snapshot.sampled_at
    ? `${online ? "Updated" : "Last update"} ${new Date(snapshot.sampled_at).toLocaleTimeString()}` : "";
}

export function watchStatus(render) {
  let lastLiveSnapshot = null;
  let missedUpdates = 0;

  async function update() {
    let snapshot;
    try {
      const response = await fetch("/api/status", {cache: "no-store", signal: AbortSignal.timeout(10000)});
      snapshot = await response.json();
      if (!["online", "unavailable", "starting"].includes(snapshot?.state) || !Array.isArray(snapshot.masters)) {
        throw new Error("Unexpected status response");
      }
    } catch {
      snapshot = {state: "unavailable", masters: [], message: "The dashboard could not fetch I/O status."};
    }
    if (snapshot.state === "online") {
      missedUpdates = 0;
      lastLiveSnapshot = snapshot;
    } else {
      missedUpdates += 1;
      if (lastLiveSnapshot) {
        const retrying = missedUpdates < 3;
        snapshot = {...lastLiveSnapshot, state: retrying ? "delayed" : "unavailable",
          message: retrying ? null : snapshot.message};
      }
    }
    try {
      render(snapshot);
    } finally {
      setTimeout(update, missedUpdates > 0 && missedUpdates < 3 ? 800 : 2000);
    }
  }

  update();
}
