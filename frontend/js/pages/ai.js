import { get } from "../api.js";
import { h } from "../dom.js";

export const title = "ИИ-модели";

const PROVIDER_KEY = { anthropic: "ANTHROPIC_API_KEY", openai: "OPENAI_API_KEY", gemini: "GEMINI_API_KEY" };

export async function render(root) {
  const s = await get("/api/ai/status");
  root.append(h("div", { class: "page-head" }, h("h1", {}, "ИИ-модели"),
    h("p", {}, "В системе несколько ИИ с разными ролями. Для каждой роли задана цепочка: если первая модель недоступна, запрос идёт ко второй. Если недоступны все, сайт продолжает работать на правилах кода.")),
    h("div", { class: s.enabled ? "notice" : "notice" }, s.enabled ? "ИИ включён хотя бы для одной роли." : "Ключи не заданы, ИИ выключен. Сайт работает на правилах кода: проверка, расчёты и арбитр от этого не зависят."),
    h("div", { class: "grid cols-3", style: "margin-top:18px" }, s.roles.map((r) => h("article", { class: "sheet" },
      h("h3", {}, r.title), h("div", { style: "margin:8px 0" }, h("span", { class: `badge ${r.available ? "s-accept" : "s-unavailable"}` }, r.available ? "доступна" : "не настроена")),
      h("ol", { class: "rules", style: "margin-top:10px" }, r.chain.map((m) => h("li", {}, `${m.title}`, h("div", { class: "muted small" }, m.model),
        h("div", { class: "small" }, m.configured ? "ключ задан" : "ключа нет", m.breaker_open ? " · временно отключена после ошибок" : ""))))))),
    h("section", { class: "sheet prose", style: "margin-top:18px" }, h("span", { class: "tag" }, "Что делает ИИ и чего не делает"),
      h("ul", {},
        h("li", {}, "Читает описание и достаёт параметры. Каждое значение проверяется кодом (допустимые границы), лишние поля отбрасываются."),
        h("li", {}, "Пересказывает итог простыми словами. Если в пересказе есть число, которого нет в данных, пересказ отбрасывается."),
        h("li", {}, "Отвечает на вопросы по нормам только по найденным пунктам, со ссылкой на них. Ответ с чужой ссылкой отбрасывается."),
        h("li", {}, "Не выносит вердикт, не считает и не подбирает цены: это делают арбитр и эксперты-код.")),
      h("h3", {}, "Как подключить"),
      h("p", {}, "Задайте ключи в переменных окружения хостинга (на Render: Environment). Ключи не хранятся в git и не показываются на сайте."),
      h("pre", { class: "code" }, Object.values(PROVIDER_KEY).join("=...\n") + "=...\nMAGI_MODEL_OPENAI=название-модели\nMAGI_MODEL_GEMINI=название-модели\n# цепочка по ролям, по желанию:\nMAGI_CHAIN_ASK=anthropic:claude-sonnet-5-5,openai:название-модели\nMAGI_LLM_DAILY_CAP=500"),
      h("p", { class: "muted small" }, `Суточный лимит обращений: ${s.daily_cap ?? "—"}, сегодня использовано: ${s.calls_today ?? "—"}. Лимит защищает ваш счёт от случайных расходов.`)));
}
