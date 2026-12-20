// Resolve the saved reading preference before the first paint.
try {
  const theme = localStorage.getItem("gki-theme");
  if (theme === "light" || theme === "dark") document.documentElement.dataset.theme = theme;
} catch { /* Storage is optional. */ }
