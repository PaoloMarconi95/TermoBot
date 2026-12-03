const form = document.getElementById("login-form");
const input = document.getElementById("password");
const submit = document.getElementById("submit");
const errorEl = document.getElementById("error");
const card = document.getElementById("card");

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  errorEl.textContent = "";
  submit.disabled = true;

  try {
    const res = await fetch("/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({ password: input.value }),
    });
    if (res.ok) {
      location.reload();
      return;
    }
    const data = await res.json().catch(() => ({}));
    errorEl.textContent = data.error || "Accesso non riuscito";
  } catch {
    errorEl.textContent = "Connessione non riuscita";
  }

  card.classList.remove("shake");
  void card.offsetWidth; // riavvia l'animazione
  card.classList.add("shake");
  input.select();
  submit.disabled = false;
});
