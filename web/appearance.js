(() => {
  const params = new URLSearchParams(location.search);
  const embedded = window.parent !== window && params.get("embed") === "fusion";
  const root = document.documentElement;
  root.dataset.layout = embedded ? "embedded" : "standalone";
  const valid = (theme) => theme === "light" || theme === "dark";
  const system = window.matchMedia("(prefers-color-scheme: dark)");
  function preference() {
    try {
      return localStorage.getItem("capture-theme");
    } catch {
      return null;
    }
  }
  const initial = embedded ? params.get("theme") : preference();
  root.dataset.theme = valid(initial)
    ? initial
    : system.matches
      ? "dark"
      : "light";
  if (embedded) {
    const allowed = new Set([
      "http://127.0.0.1:12345",
      "http://localhost:12345",
    ]);
    let ready = false;
    let parentOrigin = document.referrer
      ? new URL(document.referrer).origin
      : "";
    const notifyReady = () => {
      if (ready && allowed.has(parentOrigin))
        window.parent.postMessage({ type: "capture-ready" }, parentOrigin);
    };
    window.addEventListener("message", (event) => {
      if (!allowed.has(event.origin) || event.source !== window.parent) return;
      parentOrigin = event.origin;
      if (event.data?.type === "capture-theme" && valid(event.data.theme))
        root.dataset.theme = event.data.theme;
      if (event.data?.type === "capture-ping") notifyReady();
    });
    window.addEventListener("capture-app-ready", () => {
      ready = true;
      notifyReady();
    });
  } else {
    system.addEventListener("change", (event) => {
      if (!valid(preference()))
        root.dataset.theme = event.matches ? "dark" : "light";
    });
    window.addEventListener("DOMContentLoaded", () => {
      document.querySelector("#theme-switch").onclick = () => {
        root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
        try {
          localStorage.setItem("capture-theme", root.dataset.theme);
        } catch {
          // The current theme still works when browser storage is unavailable.
        }
      };
    });
  }
})();
