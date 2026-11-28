export class ApiError extends Error {}

async function request(path, options) {
  let res;
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 90000);
  try {
    res = await fetch(path, { ...options, signal: ctrl.signal });
  } catch (e) {
    throw new ApiError(e && e.name === "AbortError"
      ? "Сервер отвечает слишком долго (возможно, он просыпался). Повторите через минуту."
      : "Нет связи с сервером. Проверьте интернет и повторите.");
  } finally {
    clearTimeout(timer);
  }
  let data = null;
  try {
    data = await res.json();
  } catch { /* не JSON */ }
  if (!res.ok) {
    const retry = res.headers.get("Retry-After");
    const base = (data && (data.error || data.detail)) || `Ошибка сервера (${res.status}).`;
    throw new ApiError(res.status === 429 && retry ? `${base} Повторите через ${retry} с.` : base);
  }
  return data;
}

export const get = (path) => request(path);
export const post = (path, body) =>
  request(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
