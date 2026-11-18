import { post } from "../api.js";
import { h, clear } from "../dom.js";

export const title = "Спросить норматив";

const SAMPLES = ["Какая минимальная ширина лестничного марша?", "Какая ширина эвакуационного выхода допустима?", "Какой предельный прогиб плиты перекрытия?", "Какая толщина монолитной плиты нужна?"];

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
    h("p", { class: "muted small", style: "margin-top:10px" }, aiOn ? "ИИ формулирует ответ по найденным пунктам. Ссылки на пункты проверяются кодом." : "ИИ выключен (нет ключей): показываю найденные пункты как есть."));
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
      slot.append(h("p", {}, r.answer));
      if (r.mode === "ai") slot.append(h("p", { class: "muted small" }, `Ответ ИИ (${r.model}) по найденным пунктам.`));
      for (const n of r.notes) slot.append(h("p", { class: "muted small" }, n));
      if (r.sources.length) {
        slot.append(h("h3", { style: "margin-top:10px" }, "Найденные пункты"),
          h("ul", { class: "evidence" }, r.sources.map((s) => h("li", {},
            h("div", { class: "ref" }, `${s.doc}, п. ${s.clause}`, s.demo ? h("span", { class: "flag demo" }, "демо") : null,
              s.verified ? h("span", { class: "flag ok" }, "сверено") : h("span", { class: "flag" }, "не сверено"), h("span", { class: "flag" }, s.id)),
            h("div", { class: "detail" }, `${s.title}. ${s.text}`)))));
      }
    } catch (e) { clear(slot); slot.classList.add("err"); slot.append(e.message); }
    finally { btn.disabled = false; input.select(); }
  });
}
