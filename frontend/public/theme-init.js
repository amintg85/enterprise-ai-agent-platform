// Apply the saved theme before first paint to avoid a flash. Kept as a file (not inline) so the CSP can forbid inline scripts.
(function () {
  try {
    var t = localStorage.getItem("relayops.theme") || "system";
    var dark = t === "dark" || (t === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
    document.documentElement.classList.toggle("dark", dark);
  } catch (e) {}
})();
