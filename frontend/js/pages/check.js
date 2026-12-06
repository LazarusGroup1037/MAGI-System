import { post } from "../api.js";
import { h, clear, num, money } from "../dom.js";
import { EXPERT, STATUS, VERDICT, VERDICT_NOTE, SOURCE, KIND } from "../labels.js";
import { slabDiagram, deflectionCurve, triad } from "../charts.js";
import { saveHistory } from "./history.js";

export const title = "Проверка";

const EXAMPLES = [
  { name: "Пример из макета", text: "Жилой дом, 5 этажей. Лестничный марш шириной 0,9 м. Плита перекрытия, пролёт 6 м." },
  { name: "Всё в порядке", text: "5-этажный жилой дом. Ширина лестничного марша 1,2 м. Эвакуационный выход шириной 0,9 м. Плита перекрытия толщиной 200 мм, пролёт 4 м, бетон B25, нагрузка 3 кН/м2, площадь 100 м2. Бюджет 2,5 млн тенге." },
  { name: "Слабая плита", text: "Жилой дом, 6 этажей. Лестничный марш 1,2 м. Плита перекрытия толщиной 120 мм, пролёт 6 м, бетон B25, нагрузка 3 кН/м2, площадь 100 м2. Бюджет 700 000 тенге." },
  { name: "Грубое нарушение", text: "Жилой дом, 5 этажей. Лестничный марш шириной 1,2 м. Плита перекрытия толщиной 80 мм, пролёт 6 м, бетон B25, нагрузка 3 кН/м2." },
];

const FIELDS = [
  ["building_type", "Тип здания", "select", [["", "не указан"], ["residential", "жилое"], ["public", "общественное"], ["industrial", "производственное"]]],
  ["floors", "Этажность", "int"], ["stair_width_m", "Ширина лестничного марша, м", "num"],
  ["step_height_mm", "Высота ступени, мм", "num"], ["step_depth_mm", "Ширина проступи, мм", "num"],
  ["exit_width_m", "Ширина эвакуационного выхода, м", "num"], ["evac_distance_m", "Длина эвакуационного пути, м", "num"],
  ["slab_span_m", "Пролёт плиты, м", "num"], ["slab_thickness_mm", "Толщина плиты, мм", "num"],
  ["concrete_class", "Класс бетона (B25, C25/30)", "text"], ["load_kn_m2", "Нагрузка без собств. веса, кН/м²", "num"],
  ["slab_area_m2", "Площадь плиты, м²", "num"], ["budget_kzt", "Бюджет, ₸", "num"],
  ["stair_headroom_m", "Высота прохода по маршу, м", "num"], ["corridor_width_m", "Ширина общего коридора, м", "num"],
  ["evac_height_m", "Высота эвакуационного пути, м", "num"], ["ceiling_height_m", "Высота потолков жилых комнат, м", "num"],
  ["apt_corridor_height_m", "Высота внутриквартирного коридора, м", "num"], ["railing_gap_m", "Зазор между элементами ограждения, м", "num"],
  ["gsop", "ГСОП, °C·сут/год", "num"], ["wall_r", "R наружной стены, м²·°C/Вт", "num"],
  ["roof_r", "R покрытия, м²·°C/Вт", "num"], ["floor_r", "R перекрытия над подвалом, м²·°C/Вт", "num"],
  ["seismicity", "Сейсмичность площадки, баллов", "int"], ["building_height_m", "Высота здания, м", "num"],
  ["structure_system", "Тип несущей системы", "select", [["", "не указан"], ["steel_braced", "металлический каркас, рамно-связевый или связевый"], ["steel_frame", "металлический каркас, рамный"], ["rc_braced", "железобетонный каркас, рамно-связевый или связевый"], ["rc_frame", "железобетонный каркас, рамный"], ["rc_flat", "железобетонный безригельный каркас"], ["rc_wall_mono", "монолитные железобетонные стены"], ["rc_wall_panel", "крупнопанельные или объёмно-блочные стены"], ["complex_wall", "стены комплексной конструкции, монолитно-каменные"], ["masonry", "кирпичная (каменная) кладка"], ["wood", "деревянные стены или каркас"]]],
];

export async function render(root, state) {
  const meta = state.meta || {};
  const aiOn = !!meta.ai_enabled;
  const text = h("textarea", { id: "decision", rows: 5, maxlength: 20000, placeholder: "Например: Жилой дом, 5 этажей. Лестничный марш шириной 0,9 м. Плита перекрытия, пролёт 6 м." });
  const inputs = {};
  const fieldEls = FIELDS.map(([key, label, type, options]) => {
    const el = type === "select"
      ? h("select", { id: `f-${key}` }, options.map(([v, t]) => h("option", { value: v }, t)))
      : h("input", { id: `f-${key}`, type: "text", inputmode: type === "text" ? "text" : "decimal", autocomplete: "off" });
    inputs[key] = { el, type };
    return h("label", { class: "field" }, label, el);
  });
  const aiBox = h("input", { type: "checkbox", id: "use-ai", checked: aiOn, disabled: !aiOn });
  const btn = h("button", { class: "btn primary", type: "submit" }, "Проверить решение");
  const err = h("div", { class: "err", role: "alert", hidden: true });
  const out = h("div", { id: "out", "aria-live": "polite" });

  const form = h("form", { class: "sheet", novalidate: true },
    h("span", { class: "tag" }, "Исходные данные"),
    h("label", { class: "field", for: "decision" }, "Опишите проектное решение своими словами"),
    h("p", { class: "muted small", style: "margin:0 0 8px" }, "Пишите как удобно: тип здания, этажность, сейсмичность, размеры лестницы и плиты, бюджет. Можно нажать на пример ниже. Чем больше данных, тем точнее ответ."),
    text,
    h("div", { class: "row", style: "margin-top:10px" }, h("span", { class: "muted small" }, "Примеры:"),
      EXAMPLES.map((ex) => h("button", { type: "button", class: "chip", on: { click: () => { text.value = ex.text; clearFields(); text.focus(); } } }, ex.name))),
    h("details", { class: "more" }, h("summary", {}, "Или заполните параметры вручную (приоритетнее текста)"),
      h("div", { class: "fields" }, fieldEls)),
    h("div", { class: "row", style: "margin-top:16px" }, btn,
      h("label", { class: "switch", title: aiOn ? "" : "Ключи ИИ не настроены" }, aiBox, aiOn ? "С помощью ИИ" : "ИИ выключен (нет ключей)"),
      h("button", { type: "button", class: "btn small", on: { click: () => { text.value = ""; clearFields(); clear(out); err.hidden = true; } } }, "Очистить")),
    err);

  function clearFields() { for (const { el } of Object.values(inputs)) el.value = ""; }

  root.append(
    h("section", { class: "hero" },
      h("div", {},
        h("h1", {}, "Три эксперта проверяют решение. Арбитр выносит вердикт."),
        h("p", { style: "margin-top:14px" }, "Опишите проект обычными словами. Норматив сверит его с пунктами норм, Конструктор посчитает прогиб плиты, Сметчик возьмёт цены из прайсов. Итог выводит арбитр по жёстким правилам, а не нейросеть.")),
      triad()),
    form, out);

  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    err.hidden = true;
    const params = {};
    for (const [key, { el, type }] of Object.entries(inputs)) {
      const raw = el.value.trim();
      if (!raw) continue;
      if (type === "select" || type === "text") params[key] = raw;
      else {
        const v = Number(raw.replace(/\s/g, "").replace(",", "."));
        if (!Number.isFinite(v)) { showErr(`Поле «${FIELDS.find((f) => f[0] === key)[1]}»: введите число.`); return; }
        params[key] = type === "int" ? Math.round(v) : v;
      }
    }
    const body = { text: text.value.trim(), use_ai: aiBox.checked && aiOn };
    if (Object.keys(params).length) body.params = params;
    if (!body.text && !body.params) { showErr("Опишите решение или заполните хотя бы один параметр."); return; }
    btn.disabled = true; btn.textContent = "Проверяем…";
    clear(out); out.append(pipelineView(body.use_ai));
    try {
      const resp = await post("/api/check", body);
      clear(out); out.append(resultView(resp, body));
      saveHistory(body, resp);
      out.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (e) { clear(out); showErr(e.message); }
    finally { btn.disabled = false; btn.textContent = "Проверить решение"; }
  });

  function showErr(msg) { err.textContent = msg; err.hidden = false; }

  // повторное открытие из истории
  try {
    const raw = sessionStorage.getItem("magi-reopen");
    if (raw) {
      sessionStorage.removeItem("magi-reopen");
      const { body, resp } = JSON.parse(raw);
      text.value = body.text || "";
      for (const [k, v] of Object.entries(body.params || {})) if (inputs[k]) inputs[k].el.value = v;
      out.append(resultView(resp, body));
    }
  } catch { /* без восстановления */ }
}

function pipelineView(ai) {
  return h("div", { class: "sheet", style: "margin-top:20px" },
    h("div", { class: "pipeline", role: "status" }, ai ? h("span", { class: "on" }, "ИИ читает описание") : null,
      h("span", { class: "on" }, "Норматив"), h("span", { class: "on" }, "Конструктор"), h("span", { class: "on" }, "Сметчик"), h("span", {}, "Арбитр")),
    h("div", { class: "skeleton" }));
}

const badge = (status) => h("span", { class: `badge s-${status}` }, STATUS[status] || status);
const flags = () => [];

// Три карточки: ответ кодового эксперта и ответ его ИИ показываются вместе, как один ответ эксперта.
const AI_PAIR = { normativ: "ai_normativ", constructor: "ai_constructor", smetchik: "ai_smetchik" };
function mergeExperts(experts) {
  const by = Object.fromEntries(experts.map((e) => [e.expert, e]));
  return Object.keys(AI_PAIR).filter((k) => by[k]).map((k) => {
    const base = by[k], ai = by[AI_PAIR[k]];
    if (!ai) return { base, ai: null, status: base.status };
    let status = base.status;
    if (status !== "reject" && status !== "unavailable") {
      if (ai.status === "revise" && k !== "smetchik") status = "revise";
      else if (ai.status === "accept" && (status === "need_data" || status === "skipped")) status = "accept";
      else if (ai.status === "revise" && k === "smetchik") status = "revise";
    }
    return { base, ai, status };
  });
}

export function resultView(resp, body) {
  const a = resp.arbiter;
  const wrap = h("div", { class: "stack", style: "margin-top:26px" });

  wrap.append(h("section", { class: "sheet" },
    h("span", { class: "tag" }, "Вердикт арбитра"),
    h("div", { class: "verdict" },
      h("div", { class: `stamp v-${a.verdict}`, role: "img", "aria-label": `Вердикт: ${VERDICT[a.verdict]}` },
        VERDICT[a.verdict], h("small", {}, VERDICT_NOTE[a.verdict] || "")),
      h("div", {},
        h("div", { class: "agree" }, `Согласие экспертов: ${a.agreement}`, a.dissent.length ? ` · особое мнение: ${a.dissent.join(", ")}` : ""),
        h("ul", { class: "reasons" }, a.reasons.map((r) => h("li", {}, r))),
        a.questions.length ? h("div", { class: "questions" }, h("h3", {}, "Чтобы продолжить, укажите:"), h("ul", {}, a.questions.map((q) => h("li", {}, q)))) : null))));

  if (resp.ai.narrative) {
    wrap.append(h("section", { class: "sheet" }, h("span", { class: "tag" }, "Заключение простыми словами"),
      h("p", { class: "narr" }, resp.ai.narrative),
      h("p", { class: "muted small" }, "Числа в пояснении проверены по данным. Вердикт выносит арбитр по правилам.")));
  }
  for (const n of resp.notices) wrap.append(h("div", { class: "notice", role: "note" }, n));
  if (resp.ai.notes.length) wrap.append(h("div", { class: "notice" }, "Часть дополнительных проверок сейчас недоступна, ответ собран по базам."));

  wrap.append(h("div", { class: "grid cols-3" }, mergeExperts(resp.experts).map(expertCard)));

  const con = resp.experts.find((e) => e.expert === "constructor");
  if (con && con.details && con.details.result) wrap.append(constructorBlock(con));
  const sm = resp.experts.find((e) => e.expert === "smetchik");
  if (sm && sm.details && sm.details.offers && sm.details.offers.length) wrap.append(smetchikBlock(sm));

  if (resp.params.length) {
    wrap.append(h("section", { class: "sheet" }, h("span", { class: "tag" }, "Что система поняла из описания"),
      h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Параметр"), h("th", { class: "n" }, "Значение"), h("th", {}, "Откуда"))),
        h("tbody", {}, resp.params.map((p) => h("tr", {}, h("td", {}, p.label), h("td", { class: "n" }, paramValue(p)), h("td", {}, SOURCE[p.source] || p.source))))))));
  }

  wrap.append(h("div", { class: "row no-print" },
    h("button", { class: "btn", type: "button", on: { click: () => download(resp, body) } }, "Скачать отчёт (.md)"),
    h("button", { class: "btn", type: "button", on: { click: () => window.print() } }, "Печать / PDF")),
    h("p", { class: "muted small" }, resp.disclaimer));
  return wrap;
}

function paramValue(p) {
  const map = { residential: "жилое", public: "общественное", industrial: "производственное",
    steel_braced: "металлический каркас, связевый", steel_frame: "металлический каркас, рамный", rc_braced: "ж/б каркас, связевый",
    rc_frame: "ж/б каркас, рамный", rc_flat: "ж/б безригельный каркас", rc_wall_mono: "монолитные ж/б стены",
    rc_wall_panel: "крупнопанельные/объёмно-блочные стены", complex_wall: "стены комплексной конструкции", masonry: "кирпичная кладка", wood: "деревянные стены" };
  const v = map[p.value] || (typeof p.value === "number" ? (p.name === "budget_kzt" ? money(p.value) : num(p.value)) : String(p.value));
  return p.unit && p.name !== "budget_kzt" ? `${v} ${p.unit}` : v;
}

function expertCard(m) {
  const e = m.base, ai = m.ai;
  const meta = EXPERT[e.expert] || { name: e.expert, role: "" };
  const d = e.details || {};
  const extra = [];
  if (d.unchecked && d.unchecked.length) extra.push(h("details", {}, h("summary", {}, `Не проверено пунктов: ${d.unchecked.length}`),
    h("ul", { class: "notchecked" }, d.unchecked.map((u) => h("li", {}, `${u.title}: ${u.reason}`)))));
  if (d.not_applicable && d.not_applicable.length) extra.push(h("details", {}, h("summary", {}, `Не применимо пунктов: ${d.not_applicable.length}`),
    h("ul", { class: "notchecked" }, d.not_applicable.map((u) => h("li", {}, `${u.title}: ${u.reason || "условия не подходят"}`)))));
  if (d.not_checked && d.not_checked.length) extra.push(h("details", {}, h("summary", {}, "Чего расчёт не проверяет"),
    h("ul", { class: "notchecked" }, d.not_checked.map((u) => h("li", {}, u)))));
  const needs = [...(d.needs || []), ...(ai && ai.details && ai.details.needs ? ai.details.needs : [])];
  const missing = ai ? [] : e.missing_params;
  if (needs.length) extra.push(h("div", { class: "muted small" }, `Для точного ответа не хватает: ${needs.join("; ")}`));
  if (missing.length) extra.push(h("div", { class: "muted small" }, `Не хватает: ${missing.join("; ")}`));
  const evAll = e.evidence.concat(ai ? ai.evidence : []);
  const main = evAll.filter((ev) => ev.kind !== "data");
  const refs = evAll.filter((ev) => ev.kind === "data");
  const evItem = (ev) => h("li", {}, h("div", { class: "ref" }, ev.kind === "ai" ? null : h("span", { class: "flag" }, KIND[ev.kind] || ev.kind), ev.ref), h("div", { class: "detail" }, ev.detail));
  const baseNoData = ["need_data", "skipped"].includes(e.status) && ai && ["accept", "revise"].includes(ai.status);
  const showAi = ai && !(ai.status === "skipped" && !ai.evidence.length);
  return h("article", { class: "sheet expert" },
    h("header", {}, h("div", {}, h("h3", {}, meta.name), h("div", { class: "role" }, meta.role)), badge(m.status)),
    baseNoData ? null : h("p", { class: "summary" }, e.summary),
    showAi && ai.summary ? h("p", { class: baseNoData ? "summary" : "small" }, ai.summary) : null,
    main.length ? h("ul", { class: "evidence" }, main.map(evItem)) : null,
    refs.length ? h("details", {}, h("summary", {}, `Использованные справочные данные (${refs.length})`), h("ul", { class: "evidence", style: "margin-top:8px" }, refs.map(evItem))) : null,
    extra);
}

function constructorBlock(e) {
  const d = e.details, r = d.result;
  return h("section", { class: "sheet" }, h("span", { class: "tag" }, "Расчёт Конструктора: прогиб плиты"),
    h("div", { class: "grid cols-2" },
      h("div", {}, slabDiagram(d.inputs, r),
        h("p", { class: "muted small" }, r.recommended_min_mm ? `Минимальная толщина по прогибу ≈ ${num(r.recommended_min_mm, 0)} мм, с запасом ≈ ${num(r.recommended_comfort_mm, 0)} мм.` : "")),
      d.curve ? h("div", {}, deflectionCurve(d.curve, r, d.inputs)) : null),
    h("details", { class: "more" }, h("summary", {}, "Показать ход расчёта"),
      h("div", { class: "tablewrap" }, h("table", { class: "steps" }, h("thead", {}, h("tr", {}, h("th", {}, "Шаг"), h("th", {}, "Формула"), h("th", { class: "n" }, "Значение"))),
        h("tbody", {}, d.steps.map((s) => h("tr", {}, h("td", {}, s.label), h("td", {}, s.formula), h("td", { class: "n" }, `${num(s.value, 4)} ${s.unit}`))))))));
}

function smetchikBlock(e) {
  const d = e.details;
  const best = d.offers[0];
  return h("section", { class: "sheet" }, h("span", { class: "tag" }, "Расчёт Сметчика: материалы плиты по прайсам"),
    h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Поставщик"), h("th", {}, "Дата прайса"), h("th", { class: "n" }, "Итого"), h("th", {}, ""))),
      h("tbody", {}, d.offers.map((o) => h("tr", { class: o === best ? "best" : "" }, h("td", {}, o.supplier), h("td", {}, o.date), h("td", { class: "n" }, money(o.total)), h("td", {}, o === best ? "минимальные цены" : "", " ", o.demo ? h("span", { class: "flag demo" }, "демо") : null)))))),
    h("details", { class: "more" }, h("summary", {}, "Позиции и поставщики"),
      h("div", { class: "tablewrap" }, h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Позиция"), h("th", { class: "n" }, "Кол-во"), h("th", { class: "n" }, "Цена"), h("th", { class: "n" }, "Сумма"))),
        h("tbody", {}, best.lines.map((l) => h("tr", {}, h("td", {}, l.title), h("td", { class: "n" }, `${num(l.qty)} ${l.unit}`), h("td", { class: "n" }, money(l.price)), h("td", { class: "n" }, money(l.sum)))))))),
    d.incomplete && d.incomplete.length ? h("p", { class: "muted small" }, "Не учтены поставщики без полного набора позиций: ", d.incomplete.map((i) => i.supplier).join(", "), ".") : null);
}

function download(resp, body) {
  const a = resp.arbiter;
  const L = [`# Отчёт MAGI System`, ``, `Дата: ${new Date().toLocaleString("ru-RU")}`, ``, `> ${resp.disclaimer}`, ``];
  if (body.text) L.push(`## Описание решения`, ``, body.text, ``);
  L.push(`## Вердикт: ${VERDICT[a.verdict]}`, ``, `Согласие экспертов: ${a.agreement}`, ``, ...a.reasons.map((r) => `- ${r}`), ``);
  if (a.questions.length) L.push(`### Нужно уточнить`, ``, ...a.questions.map((q) => `- ${q}`), ``);
  L.push(`## Заключения экспертов`, ``);
  for (const e of resp.experts) {
    L.push(`### ${(EXPERT[e.expert] || {}).name || e.expert}: ${STATUS[e.status]}`, ``, e.summary, ``);
    for (const ev of e.evidence) L.push(`- ${ev.ref}: ${ev.detail}${ev.demo ? " (демо-данные)" : ""}`);
    L.push(``);
  }
  if (resp.params.length) L.push(`## Параметры`, ``, ...resp.params.map((p) => `- ${p.label}: ${paramValue(p)} (${SOURCE[p.source] || p.source})`), ``);
  if (resp.notices.length) L.push(`## Предупреждения`, ``, ...resp.notices.map((n) => `- ${n}`), ``);
  const blob = new Blob([L.join("\n")], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = h("a", { href: url, download: "magi-report.md" });
  document.body.append(link); link.click(); link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
