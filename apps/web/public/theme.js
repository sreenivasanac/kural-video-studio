// Runs before first paint so a saved light theme never flashes dark. A separate file because the
// page's security policy blocks inline scripts.
(function () {
  var theme = "dark";
  try {
    if (localStorage.getItem("lucid-theme") === "light") theme = "light";
  } catch (error) {
    // Storage is blocked: keep the default.
  }
  document.documentElement.dataset.theme = theme;
  document.querySelector('meta[name="theme-color"]').content = theme === "light" ? "#f3f6fa" : "#090d16";
})();
