import { h, clear } from "../dom.js";
import { VERDICT } from "../labels.js";

export const title = "История";
const KEY = "magi-history";
const MAX = 15;

function read() {
  try { const v = JSON.parse(localStorage.getItem(KEY) || "[]"); return Array.isArray(v) ? v : []; } catch { return []; }
}
function write(list) {
  try { localStorage.setItem(KEY, JSON.stringify(list)); } catch { /* память браузера недоступна */ }
}

export function saveHistory(body, resp) {
  const list = read();
  list.unshift({ t: Date.now(), body, resp });
  write(list.slice(0, MAX));
}

export async function render(root) {
  root.append(h("div", { class: "page-head" }, h("h1", {}, "История проверок"),
    h("p", {}, `Последние ${MAX} проверок хранятся только в этом браузере. На сервер они не отправляются.`)));
  const box = h("div", { class: "sheet" });
  root.append(box);
  const draw = () => {
    clear(box);
    const list = read();
    if (!list.length) {
      box.append(h("p", {}, "Пока пусто. Запустите проверку на вкладке «Проверка», и она появится здесь."),
        h("a", { class: "btn primary", href: "#/check" }, "Перейти к проверке"));
      return;
    }
    list.forEach((it, i) => box.append(h("div", { class: "hist-item" },
      h("div", {}, h("span", { class: `badge v-${it.resp.arbiter.verdict}` }, VERDICT[it.resp.arbiter.verdict]),
        h("div", { class: "small muted", style: "margin-top:4px" }, new Date(it.t).toLocaleString("ru-RU")),
        h("div", {}, (it.body.text || "Параметры из формы").slice(0, 160))),
      h("button", { class: "btn small", type: "button", on: { click: () => {
        try { sessionStorage.setItem("magi-reopen", JSON.stringify(it)); } catch { /* без восстановления */ }
        location.hash = "#/check";
      } } }, "Открыть"))));
    box.append(h("div", { class: "row", style: "margin-top:16px" },
      h("button", { class: "btn small", type: "button", on: { click: () => { write([]); draw(); } } }, "Очистить историю")));
  };
  draw();
}
