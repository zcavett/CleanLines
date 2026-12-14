// Talking to the JSON API under /api, the same endpoints listed in Swagger.
//
// These files are JavaScript modules: each one exports functions, and others import them by
// name. The browser loads main.js and follows the imports from there. No build step.

async function handle(response) {
  if (response.status === 401 && location.pathname !== "/login") {
    location.href = "/login";  // the login expired
    return new Promise(() => {});  // never finishes, so nothing runs while the page changes
  }
  if (response.status === 204) return null;
  // A crashed server answers with an HTML page rather than JSON, so do not assume.
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const error = new Error(data?.error ?? `Request failed (${response.status})`);
    error.details = data?.details;  // per-field problems from a 400
    throw error;
  }
  return data;
}

async function send(method, path, body) {
  const options = { method, headers: {} };
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  return handle(await fetch(`/api${path}`, options));
}

export const api = {
  get: (path) => send("GET", path),
  post: (path, body) => send("POST", path, body),
  put: (path, body) => send("PUT", path, body),
  patch: (path, body) => send("PATCH", path, body),
  delete: (path) => send("DELETE", path),
  // Files go as FormData. The browser sets the Content-Type itself, so we must not.
  upload: async (path, formData) => handle(await fetch(`/api${path}`, { method: "POST", body: formData })),
};
