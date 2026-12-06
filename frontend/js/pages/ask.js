import { post } from "../api.js";
import { h, clear } from "../dom.js";

export const title = "Спросить норматив";

const SAMPLES = ["Какая минимальная ширина лестничного марша?", "Какая ширина эвакуационного выхода допустима?", "Какой предельный прогиб плиты перекрытия?", "Какая толщина монолитной плиты нужна?"];

// ответ ИИ без markdown и служебных id: абзацы по строкам
function plain(text) {
  return String(text).replace(/\[[^\[\]\s]{1,40}\]/g, "").replace(/[*_`#]+/g, "").split(/\n+/)
    .map((l) => l.replace(/^\s*[-•]\s*/, "").replace(/\s+([.,;])/g, "$1").trim()).filter(Boolean);
}

export async function render(root, state) {
  const aiOn = !!(state.meta && state.meta.ai_enabled);
  root.append(h("div", { class: "page-head" }, h("h1", {}, "Спросить норматив"),
    h("p", {}, "Вопрос по нормам. Ответ строится только по найденным пунктам базы и всегда со ссылкой на пункт. Если пункта нет, система так и скажет.")));
  const input = h("input", { type: "text", maxlength: 1000, placeholder: "Например: какая минимальная ширина лестничного марша?", "aria-label": "Вопрос" });
  const btn = h("button", { class: "btn primary", type: "submit" }, "Спросить");
  const chat = h("div", { class: "chat", "aria-live": "polite" });
  const form = h("form", { class: "sheet" }, h("span", { class: "tag" }, "Вопрос"),
    h("div", { class: "row" }, h("div", { style: "flex:1;min-width:240px" }, input), btn),
    h("div", { class: "row", style: "margin-top:10px" }, SAMPLES.map((s) => h("button", { type: "button", class: "chip", on: { click: () => { input.value = s; input.focus(); } } }, s))),
    h("p", { class: "muted small", style: "margin-top:10px" }, "Ответ строится по найденным пунктам базы, источники указаны под ответом."));
  root.append(form, h("div", { style: "margin-top:20px" }, chat));

  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const q = input.value.trim();
    if (!q) return;
    btn.disabled = true;
    const slot = h("div", { class: "msg" }, "Ищу в базе…");
    chat.prepend(slot);
    chat.prepend(h("div", { class: "msg q" }, q));
    try {
      const r = await post("/api/ask", { question: q, use_ai: aiOn });
      clear(slot);
      for (const line of plain(r.answer)) slot.append(h("p", {}, line));
      for (const n of r.notes) slot.append(h("p", { class: "muted small" }, n));
      if (r.sources.length) {
        slot.append(h("h3", { style: "margin-top:10px" }, "Источники"),
          h("ul", { class: "evidence" }, r.sources.map((s) => h("li", {},
            h("div", { class: "ref" }, `${s.doc}, п. ${s.clause}`, s.verified ? h("span", { class: "flag ok" }, "сверено") : null,
              s.url ? h("a", { href: s.url, target: "_blank", rel: "noopener noreferrer", style: "margin-left:8px" }, "открыть источник") : null),
            h("div", { class: "detail" }, `${s.title}. ${s.text}`)))));
      }
    } catch (e) { clear(slot); slot.classList.add("err"); slot.append(e.message); }
    finally { btn.disabled = false; input.select(); }
  });
}
