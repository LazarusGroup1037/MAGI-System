"use strict";

const EXPERT_LABEL = new Map([
  ["normativ", "Норматив"],
  ["constructor", "Конструктор"],
  ["smetchik", "Сметчик"],
]);

const STATUS_LABEL = new Map([
  ["accept", "Принять"],
  ["revise", "Доработать"],
  ["reject", "Отклонить"],
  ["need_data", "Нужны данные"],
  ["unavailable", "Недоступен"],
]);

const VERDICT_LABEL = new Map([
  ["accept", "Принять"],
  ["accept_with_notes", "Принять с замечанием"],
  ["revise", "Доработать"],
  ["reject", "Отклонить"],
  ["need_data", "Нужны данные"],
  ["inconclusive", "Вердикт не выдан"],
]);

const decisionEl = document.getElementById("decision");
const budgetEl = document.getElementById("budget");
const checkBtn = document.getElementById("check");
const errorEl = document.getElementById("error");
const resultEl = document.getElementById("result");
const expertsEl = document.getElementById("experts");
const arbiterEl = document.getElementById("arbiter");
const stubNoteEl = document.getElementById("stub-note");
const disclaimerEl = document.getElementById("disclaimer");

// Весь текст из ответа сервера вставляется через textContent, а не innerHTML.
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function list(items) {
  const ul = el("ul");
  items.forEach((item) => ul.appendChild(el("li", null, item)));
  return ul;
}

function renderExpert(expert) {
  const card = el("article", "expert");
  card.dataset.status = expert.status;

  const title = el("h3", null, EXPERT_LABEL.get(expert.expert) ?? expert.expert);
  if (expert.stub) title.appendChild(el("span", "stub-tag", "заглушка"));
  card.appendChild(title);

  card.appendChild(el("span", "badge", STATUS_LABEL.get(expert.status) ?? expert.status));
  card.appendChild(el("p", null, expert.summary));

  if (expert.evidence.length > 0) {
    card.appendChild(list(expert.evidence.map((e) => `${e.ref}${e.detail ? ": " + e.detail : ""}`)));
  }
  if (expert.missing_params.length > 0) {
    card.appendChild(list(expert.missing_params.map((p) => `Не хватает: ${p}`)));
  }
  return card;
}

function renderArbiter(arbiter) {
  arbiterEl.replaceChildren();
  arbiterEl.dataset.verdict = arbiter.verdict;

  arbiterEl.appendChild(
    el("div", "title", `Итог арбитра: ${VERDICT_LABEL.get(arbiter.verdict) ?? arbiter.verdict}`)
  );

  let meta = `Согласие экспертов: ${arbiter.agreement}`;
  if (arbiter.dissent.length > 0) meta += `. Особое мнение: ${arbiter.dissent.join(", ")}`;
  arbiterEl.appendChild(el("div", "meta", meta));

  if (arbiter.reasons.length > 0) arbiterEl.appendChild(list(arbiter.reasons));
  if (arbiter.questions.length > 0) {
    arbiterEl.appendChild(el("div", "meta", "Уточните:"));
    arbiterEl.appendChild(list(arbiter.questions));
  }
}

function render(data) {
  expertsEl.replaceChildren(...data.experts.map(renderExpert));
  renderArbiter(data.arbiter);
  stubNoteEl.hidden = !data.stub_mode;
  disclaimerEl.textContent = data.disclaimer;
  resultEl.hidden = false;
}

function showError(message) {
  errorEl.textContent = message;
  errorEl.hidden = false;
}

async function runCheck() {
  errorEl.hidden = true;
  const text = decisionEl.value.trim();
  if (!text) {
    showError("Опишите проектное решение.");
    return;
  }

  const body = { text };
  if (budgetEl.value !== "") body.budget_kzt = Number(budgetEl.value);

  checkBtn.disabled = true;
  checkBtn.textContent = "Проверяю…";
  try {
    const response = await fetch("/api/check", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    render(await response.json());
  } catch (err) {
    showError("Не удалось выполнить проверку. Попробуйте ещё раз.");
  } finally {
    checkBtn.disabled = false;
    checkBtn.textContent = "Проверить";
  }
}

checkBtn.addEventListener("click", runCheck);
