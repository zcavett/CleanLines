import { api } from "./api.js";

const form = document.getElementById("login-form");
const error = document.getElementById("login-error");

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  error.hidden = true;
  try {
    await api.post("/session", { email: form.email.value, password: form.password.value });
    location.href = "/";
  } catch (problem) {
    error.textContent = problem.message;
    error.hidden = false;
  }
});
