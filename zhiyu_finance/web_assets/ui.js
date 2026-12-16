// Only these fixed SVG paths are used. Questions, answers and excerpts are text nodes.
const paths = {
  plus: "M12 5v14M5 12h14",
  chat: "M21 13a5 5 0 0 1-5 5H9l-6 3V8a5 5 0 0 1 5-5h8a5 5 0 0 1 5 5zM8 9h8m-8 4h5",
  pulse: "M2 12h5l3-8 4 16 3-8h5",
  database: "M4 6a8 3 0 1 0 16 0 8 3 0 1 0-16 0M4 6v12a8 3 0 0 0 16 0V6M4 12a8 3 0 0 0 16 0",
  chart: "M4 4v16h16M9 15v-4m5 4V6m5 9V9",
  trash: "M3 6h18m-12 0V3h6v3m4 0-1 15H6L5 6m5 4v7m4-7v7",
  help: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 4 3c-1 .4-1 1-1 2m0 3h.01",
  github: "M9 22v-3C4 21 5 17 3 16m12 6v-3.5q0-1.5-1-2c4-.5 7-2 7-7a6 6 0 0 0-2-4q.5-2 0-3-2 0-4 1-3-1-6 0-2-1-4-1-.5 1 0 3a6 6 0 0 0-2 4c0 5 3 6.5 7 7q-1 .5-1 2",
  external: "M7 17 17 7M7 7h10v10", panel: "M3 5a1 1 0 0 1 1-1h16a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1zM9 4v16",
  chevron: "m9 6 6 6-6 6", down: "m6 9 6 6 6-6", up: "M12 20V4M5 11l7-7 7 7",
  calendar: "M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2zM7 3v4m10-4v4M3 10h18",
  close: "M6 6l12 12M18 6 6 18", copy: "M8 8h13v13H8zM4 16H3V3h13v1",
  redo: "M3 4v6h6m-6 0a9 9 0 1 1 1 7",
  check: "M12 2 3 6v5c0 6 5 9 9 11 4-2 9-5 9-11V6zM8 12l3 3 5-6",
  document: "M5 3h10l4 4v14H5zM14 3v5h5M9 12h6m-6 4h5",
  timer: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2",
  arrow: "M4 12h16m-6-6 6 6-6 6",
  oil: "M12 2c-3 4-7 8-7 12a7 7 0 0 0 14 0c0-4-4-8-7-12ZM9 14q0 3 3 3",
  barrel: "M5 3h14v18H5zM3 8h18M3 16h18M9 3v2",
  bulb: "M8 17c0-3-3-3-3-8a7 7 0 0 1 14 0c0 5-3 5-3 8zm1 4h6",
  layers: "m2 8 10-5 10 5-10 5zM2 12l10 5 10-5M2 16l10 5 10-5",
  book: "M3 4h6q3 0 3 3v14q0-3-3-3H3zm18 0h-6q-3 0-3 3v14q0-3 3-3h6z",
  warn: "M12 3 2 21h20zM12 9v5m0 3h.01",
};
export const $ = selector => document.querySelector(selector);
export function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const path = document.createElementNS(svg.namespaceURI, "path");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  path.setAttribute("d", paths[name]);
  svg.append(path);
  return svg;
}
export function el(tag, cls, ...children) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  node.append(...children);
  return node;
}
export function button(label, css, click, symbol) {
  const b = el("button", css);
  b.type = "button";
  if (symbol) b.append(icon(symbol));
  b.append(label);
  b.onclick = click;
  return b;
}
export function detail(title, ...content) {
  $("#dialog h2").textContent = title;
  $("#detail").replaceChildren(...content);
  $("#dialog").showModal();
}
export function tool(name, description, action) {
  const node = button("", "tool", action, name);
  node.title = description;
  node.setAttribute("aria-label", description);
  return node;
}
let toastTimer;
export function toast(text) {
  clearTimeout(toastTimer);
  $("#toast").textContent = text;
  toastTimer = setTimeout(() => { $("#toast").textContent = ""; }, 2400);
}

document.querySelectorAll("[data-icon]").forEach(node => node.prepend(icon(node.dataset.icon)));
$("#close").onclick = () => $("#dialog").close();
$("#dialog").onclick = e => { if (e.target === $("#dialog")) $("#dialog").close(); };
