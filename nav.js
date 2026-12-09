(function () {
  const root = document.documentElement;
  const themeKey = "smartml-theme";
  const savedTheme = localStorage.getItem(themeKey);
  const initialTheme = savedTheme === "dark" ? "dark" : "light";
  root.dataset.theme = initialTheme;

  const themeToggle = document.querySelector(".theme-toggle");
  const updateThemeToggle = (theme) => {
    if (!themeToggle) return;
    const dark = theme === "dark";
    themeToggle.textContent = dark ? "☀" : "☾";
    themeToggle.setAttribute("aria-label", dark ? "Switch to light mode" : "Switch to dark mode");
    themeToggle.setAttribute("aria-pressed", String(dark));
    themeToggle.title = dark ? "Switch to light mode" : "Switch to dark mode";
  };
  updateThemeToggle(initialTheme);

  if (themeToggle) {
    themeToggle.addEventListener("click", () => {
      const theme = root.dataset.theme === "dark" ? "light" : "dark";
      root.dataset.theme = theme;
      localStorage.setItem(themeKey, theme);
      updateThemeToggle(theme);
    });
  }

  const toggle = document.querySelector(".nav-toggle");
  const nav = document.getElementById("site-nav");

  if (!toggle || !nav) {
    return;
  }

  toggle.addEventListener("click", () => {
    const isOpen = nav.classList.toggle("is-open");
    toggle.setAttribute("aria-expanded", String(isOpen));
  });
})();
