import { get } from "../api.js";
import { h, clear, num } from "../dom.js";
import { VERDICT } from "../labels.js";

export const title = "Качество";

export async function render(root) {
  root.append(h("div", { class: "page-head" }, h("h1", {}, "Качество системы"),
    h("p", {}, "Набор проверочных случаев с заранее известным ответом. Ожидания выведены вручную по нормам и формулам, а не подогнаны под результат. Главная метрика безопасности: «опасные пропуски», когда решение нужно было доработать или отклонить, а система приняла.")));
  const box = h("div", { class: "stack" });
  const btn = h("button", { class: "btn primary", type: "button" }, "Запустить проверку");
  root.append(h("div", { class: "row", style: "margin-bottom:18px" }, btn), box);
  const run = async () => {
    btn.disabled = true; clear(box); box.append(h("div", { class: "skeleton" }));
    try {
      const r = await get("/api/eval");
      clear(box);
      box.append(h("div", { class: "grid cols-3" },
        stat(`${r.passed} из ${r.total}`, "случаев совпало с ожиданием"),
        stat(`${num(r.accuracy * 100, 0)}%`, "точность", r.accuracy),
        stat(String(r.dangerous_misses.length), "опасных пропусков (должно быть 0)", r.dangerous_misses.length === 0 ? 1 : 0),
        stat(String(r.false_alarms.length), "лишних тревог")),
        h("section", { class: "sheet" }, h("span", { class: "tag" }, "Случаи"),
          h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["", "Случай", "Ожидалось", "Получено"].map((t) => h("th", {}, t)))),
            h("tbody", {}, r.cases.map((c) => h("tr", {}, h("td", {}, c.ok ? h("span", { class: "badge s-accept" }, "ок") : h("span", { class: "badge s-reject" }, "ошибка")),
              h("td", {}, c.title, h("div", { class: "muted small" }, c.text || "")), h("td", {}, VERDICT[c.expected] || c.expected), h("td", {}, VERDICT[c.actual] || c.actual))))))));
    } catch (e) { clear(box); box.append(h("div", { class: "err" }, e.message)); }
    finally { btn.disabled = false; }
  };
  btn.addEventListener("click", run);
  run();
}

function stat(value, label, ratio) {
  return h("div", { class: "sheet" }, h("div", { class: "bignum" }, value), h("div", { class: "muted" }, label),
    ratio !== undefined ? h("div", { class: "bar", style: "margin-top:10px" }, h("i", { style: `width:${Math.round(ratio * 100)}%` })) : null);
}
