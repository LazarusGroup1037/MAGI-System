import { svg } from "./dom.js";
import { num } from "./dom.js";

// Схема плиты: пролёт, толщина, прогиб (показан условно, не в масштабе).
export function slabDiagram(inputs, result) {
  const W = 560, H = 230, x0 = 70, x1 = 490, yTop = 92, thick = 18;
  const ratio = result.ratio;
  const sag = Math.max(4, Math.min(44, ratio * 20));
  const color = ratio > 1 ? "var(--bad)" : ratio > result.warn_ratio ? "var(--warn)" : "var(--ok)";
  const g = svg("svg", { class: "drawing", viewBox: `0 0 ${W} ${H}`, role: "img",
    "aria-label": `Схема плиты: пролёт ${num(inputs.span_m)} м, толщина ${num(inputs.thickness_mm, 0)} мм, прогиб ${num(result.deflection_mm)} мм` });
  // нагрузка
  for (let i = 0; i <= 10; i++) {
    const x = x0 + ((x1 - x0) * i) / 10;
    g.append(svg("line", { class: "load", x1: x, y1: 34, x2: x, y2: yTop - 6 }),
      svg("path", { class: "load", d: `M${x - 3},${yTop - 12} L${x},${yTop - 6} L${x + 3},${yTop - 12}` }));
  }
  g.append(svg("text", { x: (x0 + x1) / 2, y: 24, "text-anchor": "middle", text: "нагрузка q" }));
  // плита (прогнутая линия)
  const pts = [];
  for (let i = 0; i <= 40; i++) {
    const t = i / 40;
    pts.push([x0 + (x1 - x0) * t, Math.sin(Math.PI * t) * sag]);
  }
  const top = pts.map(([x, d], i) => `${i ? "L" : "M"}${x.toFixed(1)},${(yTop + d).toFixed(1)}`).join(" ");
  const bot = pts.slice().reverse().map(([x, d]) => `L${x.toFixed(1)},${(yTop + thick + d).toFixed(1)}`).join(" ");
  g.append(svg("path", { class: "conc", d: `${top} ${bot} Z` }));
  g.append(svg("line", { x1: x0, y1: yTop, x2: x1, y2: yTop, class: "grid-l", "stroke-dasharray": "3 4" }));
  // опоры
  for (const x of [x0, x1]) {
    g.append(svg("path", { class: "supp", d: `M${x},${yTop + thick} l-11,19 h22 Z` }));
  }
  // размер пролёта
  const yd = yTop + thick + 64;
  g.append(svg("line", { class: "dim", x1: x0, y1: yd, x2: x1, y2: yd }),
    svg("line", { class: "dim", x1: x0, y1: yd - 6, x2: x0, y2: yd + 6 }),
    svg("line", { class: "dim", x1: x1, y1: yd - 6, x2: x1, y2: yd + 6 }),
    svg("text", { x: (x0 + x1) / 2, y: yd + 18, "text-anchor": "middle", class: "strong", text: `L = ${num(inputs.span_m)} м` }));
  // толщина
  g.append(svg("text", { x: x1 + 14, y: yTop + 14, text: `h = ${num(inputs.thickness_mm, 0)} мм` }));
  // прогиб
  const xm = (x0 + x1) / 2;
  g.append(svg("line", { x1: xm, y1: yTop + thick, x2: xm, y2: yTop + thick + sag, stroke: color, "stroke-width": 2 }),
    svg("text", { x: xm + 8, y: yTop + thick + sag + 14, class: "strong", fill: color, text: `f = ${num(result.deflection_mm)} мм (предел ${num(result.limit_mm)} мм)` }));
  g.append(svg("text", { x: 10, y: H - 8, text: "Прогиб на схеме условный, не в масштабе." }));
  return g;
}

// Кривая «толщина → прогиб» с пределом и рекомендацией.
export function deflectionCurve(curve, result, inputs) {
  const W = 560, H = 300, L = 56, R = 18, T = 30, B = 44;
  const xs = curve.thickness_mm, ys = curve.deflection_mm;
  const xmin = xs[0], xmax = xs[xs.length - 1];
  const ymax = Math.max(Math.min(Math.max(...ys), result.limit_mm * 4), result.limit_mm * 1.3);
  const X = (v) => L + ((v - xmin) / (xmax - xmin)) * (W - L - R);
  const Y = (v) => T + (1 - Math.min(v, ymax) / ymax) * (H - T - B);
  const g = svg("svg", { class: "drawing", viewBox: `0 0 ${W} ${H}`, role: "img",
    "aria-label": "График: как прогиб плиты зависит от её толщины" });
  const yticks = 5;
  for (let i = 0; i <= yticks; i++) {
    const v = (ymax * i) / yticks;
    g.append(svg("line", { class: "grid-l", x1: L, x2: W - R, y1: Y(v), y2: Y(v) }),
      svg("text", { x: L - 8, y: Y(v) + 4, "text-anchor": "end", text: num(v, 0) }));
  }
  xs.forEach((v, i) => {
    if (i % 2 === 0) g.append(svg("text", { x: X(v), y: H - B + 18, "text-anchor": "middle", text: num(v, 0) }));
  });
  g.append(svg("text", { x: (L + W - R) / 2, y: H - 6, "text-anchor": "middle", text: "толщина плиты, мм" }),
    svg("text", { x: L - 8, y: T - 14, "text-anchor": "start", text: "прогиб, мм" }));
  g.append(svg("line", { class: "limit", x1: L, x2: W - R, y1: Y(result.limit_mm), y2: Y(result.limit_mm) }),
    svg("text", { x: L + 8, y: Y(result.limit_mm) - 6, "text-anchor": "start", fill: "var(--bad)", text: `предел L/200 = ${num(result.limit_mm)} мм` }));
  const warn = result.limit_mm * result.warn_ratio;
  g.append(svg("line", { class: "warnl", x1: L, x2: W - R, y1: Y(warn), y2: Y(warn) }));
  g.append(svg("polyline", { class: "curve", points: xs.map((v, i) => `${X(v).toFixed(1)},${Y(ys[i]).toFixed(1)}`).join(" ") }));
  const cur = xs.indexOf(inputs.thickness_mm);
  const cx = X(inputs.thickness_mm);
  g.append(svg("circle", { class: "pt", cx, cy: Y(result.deflection_mm), r: 5.5 }),
    svg("text", { x: cx + 9, y: Y(result.deflection_mm) - 8, class: "strong", text: `сейчас ${num(inputs.thickness_mm, 0)} мм` }));
  if (result.recommended_comfort_mm && result.recommended_comfort_mm !== inputs.thickness_mm && cur !== -2) {
    const rx = X(result.recommended_comfort_mm);
    const i = xs.indexOf(result.recommended_comfort_mm);
    const ry = i >= 0 ? Y(ys[i]) : Y(warn);
    g.append(svg("circle", { class: "pt-rec", cx: rx, cy: ry, r: 5.5 }),
      svg("text", { x: rx + 9, y: ry + 20, fill: "var(--ok)", class: "strong", text: `рекоменд. ${num(result.recommended_comfort_mm, 0)} мм` }));
  }
  return g;
}

// Три узла MAGI с арбитром в центре (главная страница).
export function triad() {
  const g = svg("svg", { class: "triad", viewBox: "0 0 380 340", role: "img",
    "aria-label": "Схема: три эксперта (Норматив, Конструктор, Сметчик) отправляют заключения арбитру" });
  const nodes = [
    { x: 190, y: 56, cls: "a", t: "Норматив" },
    { x: 330, y: 262, cls: "b", t: "Конструктор" },
    { x: 50, y: 262, cls: "c", t: "Сметчик" },
  ];
  g.append(svg("path", { class: "edge", d: "M190,56 L330,262 L50,262 Z" }));
  for (const n of nodes) {
    g.append(svg("path", { class: "edge", d: `M${n.x},${n.y} L190,188` }));
  }
  g.append(svg("circle", { class: "core", cx: 190, cy: 188, r: 38 }),
    svg("text", { class: "core-t", x: 190, y: 185, "text-anchor": "middle", text: "Арбитр" }),
    svg("text", { class: "core-t", x: 190, y: 200, "text-anchor": "middle", text: "правила кода" }));
  for (const n of nodes) {
    g.append(svg("g", { class: `node ${n.cls}` }, svg("circle", { cx: n.x, cy: n.y, r: 34 }),
      svg("text", { x: n.x, y: n.y + 4, "text-anchor": "middle", text: n.t })));
  }
  return g;
}
