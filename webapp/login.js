/* Login / sign-up page */
let mode = "login";
const form = document.getElementById("login-form");
const err = document.getElementById("form-error");
const btn = document.getElementById("submit-btn");

document.querySelectorAll(".login-tabs button").forEach((b) => {
  b.addEventListener("click", () => {
    mode = b.dataset.mode;
    document.querySelectorAll(".login-tabs button").forEach((x) => x.classList.toggle("on", x === b));
    btn.querySelector("span").textContent = mode === "login" ? "Sign in" : "Create account";
    document.getElementById("password").autocomplete = mode === "login" ? "current-password" : "new-password";
    document.getElementById("pw-hint").hidden = mode === "login";
    err.textContent = "";
    document.getElementById("username").focus();
  });
});

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const username = document.getElementById("username").value.trim();
  const password = document.getElementById("password").value;
  if (username.length < 3) { err.textContent = "Enter your username."; return; }
  if (password.length < (mode === "signup" ? 8 : 1)) { err.textContent = mode === "signup" ? "Password must be at least 8 characters." : "Enter your password."; return; }
  err.textContent = "";
  btn.disabled = true;
  btn.classList.add("loading");
  try {
    const res = await fetch(mode === "login" ? "/api/login" : "/api/signup", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    });
    const out = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(out.error || "Something went wrong.");
    document.querySelector(".login-card").classList.add("leaving");
    setTimeout(() => location.replace("/"), 250);
  } catch (e2) {
    err.textContent = e2.message === "Failed to fetch" ? "Can't reach the server. Is python app.py running?" : e2.message;
    form.classList.remove("shake"); void form.offsetWidth; form.classList.add("shake");
    btn.disabled = false;
    btn.classList.remove("loading");
  }
});

// Hide "Create student account" when the server has sign-up turned off (e.g. the public demo)
fetch("/api/config").then((r) => r.json()).then((c) => {
  if (c.signup) return;
  document.querySelector(".login-tabs").hidden = true;
  document.querySelector(".login-foot").textContent = "Accounts are created by an admin. Ask for a demo login.";
}).catch(() => {});
