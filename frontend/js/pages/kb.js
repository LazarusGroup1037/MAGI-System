import { get } from "../api.js";
import { h, num, money } from "../dom.js";

export const title = "Базы знаний";

const srcLink = (url, note) => (url ? h("a", { href: url, target: "_blank", rel: "noopener noreferrer", title: note || "" }, "страница") : null);
const flags = (x) => [x.demo ? h("span", { class: "flag demo" }, "демо") : null, x.verified ? h("span", { class: "flag ok" }, "сверено") : h("span", { class: "flag" }, "не сверено")];

export async function render(root) {
  const [stats, norms, mats, prices] = await Promise.all([get("/api/kb/stats"), get("/api/kb/norms"), get("/api/kb/materials"), get("/api/kb/prices")]);
  root.append(h("div", { class: "page-head" }, h("h1", {}, "Базы знаний экспертов"),
    h("p", {}, "У каждого эксперта своя база. Это обычные файлы JSON в папке data/ репозитория: добавили файл, перезапустили сервис, и эксперт использует новые данные.")));

  if (stats.problems.length) root.append(h("div", { class: "err" }, h("b", {}, "Проблемы в данных: "), stats.problems.join("; ")));

  const tabs = [
    ["Норматив", () => normsView(norms, stats)],
    ["Конструктор", () => matsView(mats, stats)],
    ["Сметчик", () => pricesView(prices, stats)],
    ["Как добавить свои данные", addView],
  ];
  const body = h("div", { class: "stack", style: "margin-top:18px" });
  const bar = h("div", { class: "row", role: "tablist" });
  const show = (i) => {
    [...bar.children].forEach((b, j) => { b.setAttribute("aria-selected", String(i === j)); b.classList.toggle("primary", i === j); });
    body.replaceChildren(tabs[i][1]());
  };
  tabs.forEach(([name], i) => bar.append(h("button", { class: "btn", type: "button", role: "tab", on: { click: () => show(i) } }, name)));
  root.append(bar, body);
  show(0);
}

function normsView(data, stats) {
  const s = stats.norms;
  return h("section", { class: "sheet" }, h("span", { class: "tag" }, "База Норматива"),
    h("p", {}, `Пунктов: ${s.total}, из них проверяемых кодом: ${s.with_rule}, сверено вручную: ${s.verified}, демо: ${s.demo}.`),
    h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["Пункт", "Название", "Требование", "Статус", "Источник"].map((t) => h("th", {}, t)))),
      h("tbody", {}, data.norms.map((n) => h("tr", {}, h("td", {}, `${n.doc}, п. ${n.clause}`, h("div", { class: "muted small" }, n.id)),
        h("td", {}, n.title), h("td", {}, n.rule ? `${n.rule.op} ${num(n.rule.value)} ${n.rule.unit}` : "только текст"), h("td", {}, flags(n)), h("td", {}, srcLink(n.url, n.note))))))));
}

function matsView(m, stats) {
  const classes = Object.entries(m.concrete);
  return h("section", { class: "sheet" }, h("span", { class: "tag" }, "База Конструктора"),
    h("p", {}, `Классов бетона: ${classes.length}, констант расчёта: ${Object.keys(m.constants || {}).length}. Значения не сверены человеком: перед защитой их нужно проверить по нормам, допущения авторов отмечены в источнике.`),
    h("div", { class: "grid cols-2" },
      h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Класс"), h("th", { class: "n" }, "E, МПа"), h("th", {}, "Источник"), h("th", {}, ""))),
        h("tbody", {}, classes.map(([k, v]) => h("tr", {}, h("td", {}, k), h("td", { class: "n" }, num(v.E_mpa, 0)), h("td", { class: "small" }, v.source), h("td", {}, flags(v))))))),
      h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Константа"), h("th", { class: "n" }, "Значение"), h("th", {}, ""))),
        h("tbody", {}, Object.entries(m.constants || {}).map(([k, v]) => h("tr", {}, h("td", {}, v.title || k, h("div", { class: "muted small" }, v.source || "")), h("td", { class: "n" }, `${num(v.value)} ${v.unit || ""}`), h("td", {}, flags(v)))))))));
}

function pricesView(p, stats) {
  return h("section", { class: "sheet" }, h("span", { class: "tag" }, "База Сметчика"),
    h("p", {}, `Позиций прайса: ${stats.prices.total}, поставщиков: ${stats.prices.suppliers}. Сметчик берёт цены только отсюда, с указанием поставщика и даты. Цены сняты с открытых страниц, сами страницы дату не указывают.`),
    h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, ["Поставщик", "Позиция", "Ед.", "Цена", "Дата снятия", "Источник"].map((t, i) => h("th", { class: i === 3 ? "n" : "" }, t)))),
      h("tbody", {}, p.items.map((i) => h("tr", {}, h("td", {}, i.supplier), h("td", {}, i.title), h("td", {}, i.unit), h("td", { class: "n" }, money(i.price_kzt)), h("td", {}, i.date), h("td", {}, i.demo ? h("span", { class: "flag demo" }, "демо") : null, srcLink(i.url, i.note))))))),
    h("h3", { style: "margin-top:16px" }, "Нормы расхода"),
    h("ul", {}, Object.values(p.consumption || {}).map((c) => h("li", {}, `${c.title}: ${num(c.value)} ${c.unit}. ${c.source}`))));
}

function addView() {
  const code = (t) => h("pre", { class: "code" }, t);
  return h("section", { class: "sheet prose" }, h("span", { class: "tag" }, "Инструкция"),
    h("h3", {}, "1. Норматив: добавить пункт нормы"),
    h("p", {}, "Откройте data/normativ/ (можно создать новый файл рядом с демо) и добавьте запись. Пункт должен быть настоящим: документ, номер пункта, редакция и дословный текст."),
    code(`{
  "id": "SP-X-4.2",
  "doc": "Название документа",
  "clause": "4.2",
  "edition": "2023",
  "title": "Ширина лестничного марша",
  "text": "Дословный текст пункта...",
  "topic": "stairs",
  "rule": { "param": "stair_width_m", "op": ">=", "value": 1.05, "unit": "м", "reject_beyond": 0.8 },
  "applies": { "building_type": ["residential"], "floors_min": 4 },
  "verified": true
}`),
    h("p", {}, "Поле rule нужно, чтобы Норматив мог проверять число кодом. Если пункта нет в базе, система отвечает «не найдено» и ничего не выдумывает. Когда вы сверили пункт с официальным текстом, поставьте verified: true и уберите demo."),
    h("h3", {}, "2. Конструктор: свойства материалов"),
    h("p", {}, "Файл data/constructor/: модули упругости бетона по классам и константы расчёта (допустимый прогиб, коэффициент жёсткости). Если данных нет, расчёт не запускается и возвращает список недостающих."),
    h("h3", {}, "3. Сметчик: прайс"),
    h("p", {}, "Файл data/smetchik/: цены поставщиков с датой. Без поставщика и даты запись не принимается."),
    h("h3", {}, "4. Проверить и применить"),
    code(`python backend/tools/validate_data.py     # проверка структуры данных
pytest                                      # тесты
git add data && git commit -m "Добавлены пункты норм" && git push`),
    h("p", {}, "После пуша хостинг пересоберёт сайт и эксперты получат новые данные. Подробнее: data/README.md."));
}
