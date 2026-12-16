import { $, el, button, icon, detail } from "./ui.js";

const percent = (a, total) => total ? (100 * a / total).toFixed(2) + "%" : "—";
const count = (rows, key) => rows.reduce((total, row) => total + Number(row[key]), 0);

function grade(row) {
  if (row.correct) return row.refused ? "正确拒答" : "通过";
  if (row.refused) return "误拒答";
  if (!row.answerable) return "应拒未拒";
  if (!row.numeric) return "数值或单位";
  if (!row.entity_value) return "归属错误";
  return "引用不符";
}
function badge(row) {
  return el("span", "badge " + (row.correct ? "verified" : "partial"), grade(row));
}
function select(id, label, options) {
  const node = el("select", "filter");
  node.id = id;
  node.setAttribute("aria-label", label);
  for (const [value, text] of options) node.append(new Option(text, value));
  return node;
}
function metrics(rows) {
  const answerable = rows.filter(row => row.answerable);
  const yes = answerable.length;
  const no = rows.length - yes;
  const correct = count(rows, "correct");
  const correctRefusals = count(rows.filter(r => !r.answerable), "correct");
  const items = [
    ["严格通过", correct + " / " + rows.length, percent(correct, rows.length)],
    ["Recall@6", percent(count(answerable, "recall@6"), yes),
      "MRR@6  " + (yes ? (count(answerable, "mrr") / yes).toFixed(3) : "—")],
    ["引用完全匹配", percent(count(answerable, "citation_exact"), yes),
      "误拒答 " + count(answerable, "refused") + " / " + yes],
    ["正确拒答", correctRefusals + " / " + no,
      "无依据风险 " + count(rows, "unsupported") + " / " + rows.length],
  ];
  return el("div", "scores", ...items.map(([label, value, hint]) =>
    el("div", "", label, el("strong", "", value), el("small", "", hint))));
}
function showCase(q, data, active) {
  const gold = [...new Set(q.targets.map(target => target.source))];
  const nodes = [el("h3", "", q.question), el("p", "muted", q.category + " · " + q.lang + " · " + q.split)];
  function article(id) {
    const row = data.news[id];
    return el("blockquote", "", row.date + " · " + id.split(":").at(-1), el("p", "", row.text));
  }
  nodes.push(el("h3", "", "标准证据"));
  if (gold.length) nodes.push(...gold.map(article));
  else nodes.push(el("p", "", "材料不足，预期拒答。"));
  const order = [active, ...Object.keys(data.runs).filter(k => k !== active)];
  for (const key of order) {
    const run = data.runs[key];
    const row = run.results[q.id];
    const refs = row.cited.map(id => id.split(":").at(-1));
    const hits = row.ranked.map(id => id.split(":").at(-1));
    nodes.push(el("div", "run-title", el("strong", "", run.label), badge(row)),
      el("pre", "", row.answer),
      el("p", "muted", "引用 " + (refs.join("、") || "无") + "  ·  检索 " + (hits.join("、") || "无")));
    for (const id of row.cited.filter(ref => !gold.includes(ref))) nodes.push(article(id));
  }
  detail("逐题对照 · " + q.id, ...nodes);
  $("#dialog").scrollTop = 0;
}

function render(root, data) {
  const runs = Object.entries(data.runs);
  const run = select("run", "评测版本", runs.map(([key, value]) => [key, value.label]));
  const split = select("split", "选择分区", [["", "全部分区"], ["dev", "开发集"], ["test", "测试集"]]);
  const types = [...new Set(data.cases.map(q => q.category))];
  const type = select("category", "选择题型", [["", "全部题型"], ...types.map(t => [t, t])]);
  const outcome = select("outcome", "作答结果", [
    ["", "全部结果"], ["failed", "未通过"], ["risk", "无依据风险"], ["false", "误拒答"],
    ["improved", "基线错、本版对"], ["regressed", "基线对、本版错"]]);
  const search = el("input", "filter");
  search.type = "search";
  search.placeholder = "搜索题号或关键词";
  search.setAttribute("aria-label", search.placeholder);
  const stats = el("div");
  const cases = el("div", "case-list");
  const info = el("div", "eval-note");
  const download = el("a", "chip", "下载评测数据");
  download.href = "/assets/evaluation.json";
  download.download = "zhiyu-evaluation.json";
  root.replaceChildren(el("div", "eval-head", el("h1", "", "评测中心"), run),
    el("p", "muted", "固定合成语料 · " + Object.keys(data.news).length + " 条快讯 · " +
      data.cases.length + " 道题 · 已保存的离线回归结果"), stats, info,
    el("div", "filters", split, type, outcome, search), cases,
    el("div", "eval-end", download, "数据指纹 " + data.fingerprint.slice(0, 12)));
  function refresh() {
    const current = data.runs[run.value];
    const base = data.runs.baseline;
    const lookup = search.value.trim().toLowerCase();
    const selected = data.cases.filter(q =>
      (!split.value || split.value === q.split) && (!type.value || type.value === q.category));
    stats.replaceChildren(metrics(selected.map(q => current.results[q.id])));
    const caption = current.mode === "snapshot"
      ? "只读规则直接查证，单独用 BM25 测检索。"
      : "MiniLM 向量检索与词项覆盖加权，使用本地 Qwen 0.5B。";
    info.textContent = caption + "上方指标按分区和题型统计。结果筛选和搜索只影响下方列表。题库已用于排错，分数仅供回归对照。";
    const visible = selected.filter(q => {
      if (!(q.id + q.question).toLowerCase().includes(lookup)) return false;
      const r = current.results[q.id];
      switch (outcome.value) {
        case "failed": return !r.correct;
        case "risk": return r.unsupported;
        case "false": return r.answerable && r.refused;
        case "improved": return r.correct && !base.results[q.id].correct;
        case "regressed": return !r.correct && base.results[q.id].correct;
        default: return true;
      }
    });
    cases.replaceChildren(el("div", "case-header", "逐题对照  ·  " + visible.length + " 题"));
    if (!visible.length) cases.append(el("p", "empty-list", "当前条件下没有题目。"));
    for (const q of visible) {
      const b = button("", "case", () => showCase(q, data, run.value));
      b.append(el("span", "case-id", q.id), el("span", "case-question", q.question),
        badge(current.results[q.id]), icon("chevron"));
      cases.append(b);
    }
  }
  for (const node of [run, split, type, outcome, search]) node.oninput = refresh;
  refresh();
}

let cache;
export async function evaluation() {
  const root = el("div", "evaluation", "正在读取评测结果…");
  $("#result").replaceChildren(root);
  try {
    if (!cache) {
      const res = await fetch("/assets/evaluation.json");
      if (!res.ok) throw Error();
      cache = await res.json();
    }
    render(root, cache);
  } catch {
    root.replaceChildren(el("p", "warning", "未能读取评测数据。"), button("重试", "chip", evaluation));
  }
}
