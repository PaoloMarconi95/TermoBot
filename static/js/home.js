const body = document.body;
const powerBtn = document.getElementById("power");
const resetBtn = document.getElementById("reset");
const logoutBtn = document.getElementById("logout");
const statusEl = document.getElementById("status");
const metaEl = document.getElementById("meta");
const toastEl = document.getElementById("toast");

const POLL_MS = 20000;
let busy = false;
let toastTimer;

async function api(path, method = "GET") {
  const res = await fetch(path, {
    method,
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    body: method === "POST" ? "{}" : undefined,
  });
  if (res.status === 401) {
    location.reload(); // sessione scaduta: torna al login
    throw new Error("Sessione scaduta");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || "Qualcosa è andato storto");
  return data;
}

function formatWhen(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  const time = d.toLocaleTimeString("it-CH", { hour: "2-digit", minute: "2-digit" });
  const now = new Date();
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  if (d.toDateString() === now.toDateString()) return `aggiornato oggi alle ${time}`;
  if (d.toDateString() === yesterday.toDateString()) return `aggiornato ieri alle ${time}`;
  return `aggiornato il ${d.toLocaleDateString("it-CH", { day: "numeric", month: "short" })} alle ${time}`;
}

function render(state) {
  body.classList.toggle("is-on", state.acceso);
  body.classList.toggle("is-off", !state.acceso);
  statusEl.textContent = state.acceso ? "acceso" : "spento";
  metaEl.textContent = formatWhen(state.updated_at);
}

function toast(message, isError = false) {
  clearTimeout(toastTimer);
  toastEl.textContent = message;
  toastEl.classList.toggle("error", isError);
  toastEl.classList.add("show");
  toastTimer = setTimeout(() => toastEl.classList.remove("show"), 3200);
}

async function refresh() {
  if (busy) return;
  try {
    render(await api("/api/state"));
  } catch {
    /* rete assente: riprova al prossimo giro */
  }
}

powerBtn.addEventListener("click", async () => {
  if (busy) return;
  busy = true;
  powerBtn.disabled = true;
  body.classList.add("is-busy");
  try {
    render(await api("/api/press", "POST"));
    navigator.vibrate?.(30);
  } catch (err) {
    toast(err.message, true);
  } finally {
    busy = false;
    powerBtn.disabled = false;
    body.classList.remove("is-busy");
  }
});

resetBtn.addEventListener("click", async () => {
  try {
    render(await api("/api/reset", "POST"));
    toast("Segnato come spento");
  } catch (err) {
    toast(err.message, true);
  }
});

logoutBtn.addEventListener("click", async () => {
  try {
    await api("/api/logout", "POST");
  } finally {
    location.reload();
  }
});

render({
  acceso: body.classList.contains("is-on"),
  updated_at: body.dataset.updatedAt || null,
});
setInterval(() => document.visibilityState === "visible" && refresh(), POLL_MS);
document.addEventListener("visibilitychange", () => document.visibilityState === "visible" && refresh());
