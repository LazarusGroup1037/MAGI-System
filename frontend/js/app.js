import { get } from "./api.js";
import { h, clear } from "./dom.js";

const ROUTES = {
  check: () => import("./pages/check.js"),
  ask: () => import("./pages/ask.js"),
  kb: () => import("./pages/kb.js"),
  how: () => import("./pages/how.js"),
  quality: () => import("./pages/quality.js"),
  ai: () => import("./pages/ai.js"),
  history: () => import("./pages/history.js"),
  about: () => import("./pages/about.js"),
};

export const state = { meta: null };
const view = document.getElementById("view");
let token = 0;

async function render() {
  const name = (location.hash.replace(/^#\//, "").split("?")[0]) || "check";
  const loader = ROUTES[name] || ROUTES.check;
  const current = ++token;
  document.querySelectorAll(".nav a").forEach((a) => {
    if (a.dataset.route === (ROUTES[name] ? name : "check")) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
  document.getElementById("nav").classList.remove("open");
  document.getElementById("menu-btn").setAttribute("aria-expanded", "false");
  clear(view);
  view.append(h("div", { class: "skeleton", "aria-busy": "true" }));
  try {
    const mod = await loader();
    if (current !== token) return;
    clear(view);
    await mod.render(view, state);
    document.title = `${mod.title || "MAGI System"} — MAGI System`;
    if (!location.hash.includes("keep")) window.scrollTo(0, 0);
  } catch (e) {
    if (current !== token) return;
    clear(view);
    view.append(h("div", { class: "err" }, "Не удалось открыть страницу: ", e.message || "ошибка"));
  }
}

function setupChrome() {
  const themeBtn = document.getElementById("theme-btn");
  themeBtn.addEventListener("click", () => {
    const cur = document.documentElement.getAttribute("data-theme")
      || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
    const next = cur === "light" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", next);
    try { localStorage.setItem("magi-theme", next); } catch { /* без сохранения */ }
  });
  const menu = document.getElementById("menu-btn");
  menu.addEventListener("click", () => {
    const open = document.getElementById("nav").classList.toggle("open");
    menu.setAttribute("aria-expanded", String(open));
  });
}

async function loadMeta() {
  try {
    state.meta = await get("/api/meta");
    document.getElementById("tb-team").textContent = state.meta.team;
    document.getElementById("tb-version").textContent =
      `v${state.meta.version}${state.meta.commit ? ` · ${state.meta.commit}` : ""}`;
    const b = document.getElementById("demo-banner");
    if (state.meta.demo_data) {
      b.textContent = "Учебная версия: нормы, значения и цены в базах демонстрационные. Результаты нельзя использовать как заключение.";
      b.hidden = false;
    } else if (state.meta.unverified_data) {
      b.textContent = "Данные собраны из открытых источников (ширина лестничных маршей из СП РК 3.02-101-2012; эвакуация и прогибы пока по российским сводам правил; цены поставщиков Алматы) и ещё не сверены командой. Результаты нельзя использовать как заключение.";
      b.hidden = false;
    }
  } catch { state.meta = { ai_enabled: false, demo_data: true, topics: {} }; }
}

setupChrome();
window.addEventListener("hashchange", render);
loadMeta().then(render);
