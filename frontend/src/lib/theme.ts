export type ThemeMode = "system" | "light" | "dark";
const KEY = "tsuzuri.theme";

export function getTheme(): ThemeMode {
  try {
    const value = localStorage.getItem(KEY);
    return value === "light" || value === "dark" ? value : "system";
  } catch {
    return "system";
  }
}

export function applyTheme(mode: ThemeMode = getTheme()) {
  const dark = mode === "dark" || (mode === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.classList.toggle("dark", dark);
}

export function setTheme(mode: ThemeMode) {
  try {
    localStorage.setItem(KEY, mode);
  } catch {
    /* 保存できなくても今回は反映する */
  }
  applyTheme(mode);
}
