export const EXPERT = {
  normativ: { name: "Норматив", role: "Сверяет решение с пунктами норм" },
  constructor: { name: "Конструктор", role: "Считает прогиб плиты кодом" },
  smetchik: { name: "Сметчик", role: "Считает стоимость по прайсам" },
  ai_expert: { name: "ИИ-помощник", role: "Закрывает пробелы, которых нет в базе" },
};
export const STATUS = {
  accept: "Принять", revise: "Доработать", reject: "Отклонить",
  need_data: "Нужны данные", unavailable: "Недоступен", skipped: "Не применимо",
};
export const VERDICT = {
  accept: "Принять", accept_with_notes: "Принять с замечаниями", revise: "Доработать",
  reject: "Отклонить", need_data: "Нужны данные", inconclusive: "Вердикта нет",
};
export const VERDICT_NOTE = {
  accept: "Проверенное соответствует нормам",
  accept_with_notes: "Безопасность в порядке, есть замечания по стоимости",
  revise: "Есть нарушения, которые можно исправить",
  reject: "Грубое нарушение, решение не годится",
  need_data: "Без этих данных проверить нельзя",
  inconclusive: "Эксперт по безопасности не ответил",
};
export const SOURCE = { form: "из формы", text: "из текста", ai: "извлёк ИИ" };
export const KIND = { norm: "Норма", calculation: "Расчёт", price: "Прайс", ai: "Ответ ИИ", data: "Справочные данные" };
