// Presentations: a preview to edit, present and download as PowerPoint.
// The layouts, sizes and places are those of services/slides.py. Change both together.

import { download } from "./artifacts.js";
import { COLOURS } from "./design.js";

const WIDE = 13.333, HIGH = 7.5, EDGE = 0.8, INNER = WIDE - 2 * EDGE; // inches
const DARK = new Set(["title", "section", "closing"]);
const MOST = { heading: 160, text: 500, point: 180, name: 60, short: 140, value: 14, label: 90, cell: 120 };

// ---- sizes ----

const room = (c) => (c.codePointAt(0) > 0x2e80 ? 1 : c.codePointAt(0) > 0x900 || (c !== c.toLowerCase() && c === c.toUpperCase()) ? 0.64 : 0.5);

/** About how many lines a text takes. */
function linesOf(text, size, width) {
  const most = (width * 72) / size;
  let count = 0;
  for (const paragraph of text.split("\n")) {
    let used = 0;
    count += 1;
    for (const word of paragraph.split(/\s+/).filter(Boolean)) {
      const long = [...word].reduce((sum, c) => sum + room(c), 0);
      if (used && used + long > most) { used = 0; count += 1; }
      used += long + 0.25;
      count += Math.floor(long / most);
    }
  }
  return count;
}

/** The largest size at which all paragraphs fit in the box. */
function fit(texts, width, height, largest, smallest, gap = 0) {
  let size = largest;
  while (size > smallest && texts.reduce((sum, t) => sum + linesOf(t, size, width) * size * 1.2 + gap * size, 0) > height * 72) size -= 1;
  return size;
}

function blend(a, b, share) {
  const parts = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  const to = parts(b);
  return `#${parts(a).map((x, i) => Math.round(x + (to[i] - x) * share).toString(16).padStart(2, "0")).join("")}`;
}

function shades(name) {
  const [dark, light, accent] = COLOURS[name];
  return { dark, light, accent, ink: "#21292e", white: "#ffffff", soft: "#7a8783",
    marks: [dark, accent, blend(dark, accent, 0.5), blend(dark, "#ffffff", 0.5), blend(accent, "#ffffff", 0.4), "#7a8783"] };
}

// ---- one slide ----

/** Draws slide `at`. With `edit`, its words can be typed over. */
function drawSlide(ui, deck, at, edit) {
  const { el } = ui;
  const s = deck.slides[at];
  const c = shades(deck.colour);
  const face = el("div", { class: "face" });
  const put = (node, x, y, w, h) => {
    Object.assign(node.style, { left: `${(x / WIDE) * 100}%`, top: `${(y / HIGH) * 100}%`, width: `${(w / WIDE) * 100}%`, height: `${(h / HIGH) * 100}%` });
    face.append(node);
    return node;
  };
  const form = (x, y, w, h, colour, round = "0") => {
    const node = put(el("i", {}), x, y, w, h);
    node.style.background = colour;
    node.style.borderRadius = round;
  };
  const points = (n) => `calc(${n} * var(--pt))`;

  /** A text that saves itself in `from[key]`. In a list, Enter adds a line. */
  const words = (from, key, most, list) => {
    const node = el("span", { dir: "auto" }, from[key]);
    if (!edit) return node;
    node.setAttribute("contenteditable", "plaintext-only");
    if (!node.isContentEditable && node.contentEditable !== "plaintext-only") node.setAttribute("contenteditable", "true");
    node.setAttribute("role", "textbox");
    node.setAttribute("aria-label", typeof key === "number" ? `Line ${key + 1}` : key);
    node.addEventListener("input", () => {
      from[key] = node.textContent.slice(0, most);
      edit.typed(face);
    });
    node.addEventListener("keydown", (event) => {
      if (event.isComposing) return;
      if (event.key === "Enter") {
        event.preventDefault();
        if (!list || from.length >= list) return node.blur();
        from.splice(key + 1, 0, "");
        edit.changed(from, key + 1);
      } else if (event.key === "Backspace" && list && from.length > 1 && !node.textContent) {
        event.preventDefault();
        from.splice(key, 1);
        edit.changed(from, Math.max(0, key - 1));
      }
    });
    if (edit.focus?.from === from && edit.focus.key === key) edit.focus.node = node;
    return node;
  };
  const box = (x, y, w, h, texts, size, { colour = c.ink, bold, gap = 0, at: place = "start", bullets } = {}) => {
    const node = put(el("div", { class: bullets ? "lines dots" : "lines" }, texts.map((t, i) => {
      const line = el("p", {}, t);
      if (i && gap) line.style.marginTop = points(size * gap);
      if (bullets) line.style.paddingInlineStart = points(size);
      return line;
    })), x, y, w, h);
    Object.assign(node.style, { fontSize: points(size), color: colour, fontWeight: bold ? "700" : "400", justifyContent: place });
    if (bullets) node.style.setProperty("--dot", c.accent);
    return node;
  };
  const list = (from, most, limit) => from.map((_, i) => words(from, i, most, limit));
  const textAndPoints = () => [...(s.text ? [words(s, "text", MOST.text)] : []), ...list(s.points, MOST.point, 7)];
  const plain = () => [...(s.text ? [s.text] : []), ...s.points];

  const LAYOUTS = {
    points() {
      let top = 2;
      if (s.text) {
        const size = fit([s.text], INNER, s.points.length ? 1.3 : 4.4, 24, 16);
        const high = (linesOf(s.text, size, INNER) * size * 1.2) / 72;
        box(EDGE, top, INNER, high, [words(s, "text", MOST.text)], size);
        top += high + 0.3;
      }
      if (!s.points.length) return;
      const size = fit(s.points, INNER - 0.4, 6.7 - top, 26, 15, 0.55);
      box(EDGE, top, INNER, 6.7 - top, list(s.points, MOST.point, 7), size, { gap: 0.55, bullets: true });
    },
    columns() {
      const count = s.columns.length, gap = 0.35;
      let top = 2.05, high = 4.55;
      if (s.text) {
        box(EDGE, top - 0.1, INNER, 0.7, [words(s, "text", MOST.text)], fit([s.text], INNER, 0.7, 20, 14));
        top += 0.75;
        high -= 0.75;
      }
      const wide = (INNER - gap * (count - 1)) / count, inner = wide - 0.7;
      const head = Math.min(...s.columns.map((x) => fit([x.heading], inner, 0.75, 24, 15)));
      const size = Math.min(...s.columns.map((x) => fit(x.points, inner - 0.3, high - 1.6, 20, 12, 0.45)));
      s.columns.forEach((column, i) => {
        const x = EDGE + i * (wide + gap);
        form(x, top, wide, high, c.light, points(10));
        form(x + 0.35, top + 0.35, 0.5, 0.09, c.accent);
        box(x + 0.35, top + 0.55, inner, 0.8, [words(column, "heading", MOST.name)], head, { colour: c.dark, bold: true });
        box(x + 0.35, top + 1.4, inner, high - 1.6, list(column.points, MOST.short, 5), size, { gap: 0.45, bullets: true });
      });
    },
    stats() {
      const gap = 0.5, wide = (INNER - gap * (s.stats.length - 1)) / s.stats.length;
      const longest = s.stats.reduce((a, b) => (b.value.length > a.length ? b.value : a), "");
      let size = 72;
      while (size > 20 && linesOf(longest, size, wide) > 1) size -= 2;
      const small = Math.min(...s.stats.map((x) => fit([x.label], wide, 1.3, 20, 13)));
      s.stats.forEach((stat, i) => {
        const x = EDGE + i * (wide + gap);
        form(x, 2.35, wide, 0.06, c.accent);
        box(x, 2.55, wide, 1.3, [words(stat, "value", MOST.value)], size, { colour: c.dark, bold: true, at: "center" });
        box(x, 3.9, wide, 1.35, [words(stat, "label", MOST.label)], small);
      });
      if (plain().length) box(EDGE, 5.4, INNER, 1.3, textAndPoints(), fit(plain(), INNER, 1.3, 20, 12), { gap: 0.2 });
    },
    chart() {
      const beside = plain(), wide = beside.length ? 7.9 : INNER;
      put(drawChart(s.chart, c, wide * 72, 4.8 * 72, s.heading), EDGE, 1.95, wide, 4.8);
      if (!beside.length) return;
      const width = INNER - wide - 0.4;
      box(EDGE + wide + 0.4, 2.1, width, 4.5, textAndPoints(), fit(beside, width, 4.4, 20, 12, 0.5), { gap: 0.5, at: "center" });
    },
    table() {
      let top = 2;
      if (s.text) {
        box(EDGE, top - 0.1, INNER, 0.6, [words(s, "text", MOST.text)], fit([s.text], INNER, 0.6, 18, 13));
        top += 0.65;
      }
      const sum = (list) => list.reduce((a, b) => a + b, 0);
      let most = s.table[0].map((_, i) => Math.max(...s.table.map((r) => r[i].length)) + 4);
      const all = sum(most);
      most = most.map((m) => Math.max(m, all * 0.12));
      const wides = most.map((m) => (INNER * m) / sum(most));
      let size = 18, high;
      for (; ; size -= 1) {
        high = s.table.map((r) => (Math.max(...r.map((cell, i) => linesOf(cell, size, wides[i] - 0.3))) * size * 1.2) / 72 + 0.2);
        if (sum(high) <= 6.65 - top || size <= 10) break;
      }
      const share = Math.min(1.35, (6.65 - top) / sum(high));
      const node = put(el("table", {}, s.table.map((row, r) => {
        const line = el("tr", {}, row.map((_, i) => {
          const cell = el(r ? "td" : "th", {}, words(row, i, MOST.cell));
          cell.style.width = `${(wides[i] / INNER) * 100}%`;
          return cell;
        }));
        line.style.height = points(high[r] * share * 72);
        line.style.background = r ? (r % 2 ? c.white : c.light) : c.dark;
        line.style.color = r ? c.ink : c.white;
        return line;
      })), EDGE, top, INNER, sum(high) * share);
      node.style.fontSize = points(size);
    },
    quote() {
      face.style.background = c.light;
      box(EDGE, 1.75, 1.2, 1.4, ["\u201c"], 110, { colour: c.accent, bold: true });
      box(EDGE + 1.1, 2.2, INNER - 1.4, 3.6, [words(s, "text", MOST.text)], fit([s.text], INNER - 1.4, 3.3, 36, 18), { at: "center" });
      if (s.points.length) box(EDGE + 1.1, 6, INNER - 1.4, 0.6, [words(s.points, 0, MOST.point)], 18);
    },
  };

  face.style.background = c.white;
  if (DARK.has(s.layout)) {
    const first = at === 0, photo = first && deck.file;
    const width = photo ? 6.4 : 9.6;
    face.style.background = c.dark;
    if (photo) {
      put(el("img", { src: `/api/files/${deck.file}`, alt: "", onerror: () => { if (deck.file) edit?.lost?.(); } }), WIDE - 5.5, 0, 5.5, HIGH);
    } else {
      const big = s.layout === "section" ? 4.6 : 5.6, x = WIDE - big * 0.72, y = HIGH - big * 0.72;
      form(x, y, big, big, c.accent, "50%");
      form(x + big / 4, y + big / 4, big / 2, big / 2, c.dark, "50%");
    }
    form(EDGE, 1.15, 0.42, 0.42, c.accent);
    box(EDGE, 1.5, width, 2.8, [words(s, "heading", MOST.heading)], fit([s.heading], width, 2.7, first ? 54 : 44, 28), { colour: c.white, bold: true, at: "end" });
    if (plain().length) box(EDGE, 4.6, width, 2.1, textAndPoints(), fit(plain(), width, 2.1, 24, 14, 0.35), { colour: c.light, gap: 0.35 });
  } else {
    form(0, 0, 0.2, HIGH, c.dark);
    form(0, 0.62, 0.2, 0.62, c.accent);
    box(EDGE, 0.55, INNER, 1.2, [words(s, "heading", MOST.heading)], fit([s.heading], INNER, 1.15, 34, 22), { colour: c.dark, bold: true });
    LAYOUTS[s.layout]();
    if (s.source) box(EDGE, 6.92, 10, 0.3, [`Source: ${s.source.replace(/^source: */i, "")}`], 12, { colour: c.soft });
    box(WIDE - EDGE - 1, 6.92, 1, 0.3, [String(at + 1)], 12, { colour: c.soft }).style.textAlign = "right";
  }
  return el("div", { class: "slide" }, face);
}

// ---- charts ----

function svg(tag, props, ...kids) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(props)) node.setAttribute(k, v);
  node.append(...kids.flat().filter((x) => x !== null));
  return node;
}

/** Writes a number with its unit: ₹40, 40%, 40 lakh. */
function counter(unit, whole) {
  const money = /^(₹|\$|€|£|rs\.?|inr|usd)$/i.test(unit);
  return (n) => {
    const text = n.toLocaleString("en-US", { minimumFractionDigits: whole ? 0 : 1, maximumFractionDigits: whole ? 0 : 2 });
    if (money) return `${unit}${/[a-z.]$/i.test(unit) ? " " : ""}${text}`;
    return unit ? `${text}${/^\p{L}/u.test(unit) ? " " : ""}${unit}` : text;
  };
}

function wrapLabel(text, width, size) {
  const most = Math.max(3, Math.floor(width / (size * 0.52))), lines = [""];
  for (const word of text.split(/\s+/)) {
    const line = lines.at(-1);
    if (line && line.length + word.length + 1 > most) lines.push(word);
    else lines[lines.length - 1] = line ? `${line} ${word}` : word;
  }
  const kept = lines.slice(0, 2).map((l) => (l.length > most ? `${l.slice(0, most - 1)}…` : l));
  if (lines.length > 2 && !kept[1].endsWith("…")) kept[1] = `${kept[1].slice(0, most - 1)}…`;
  return kept;
}

function drawChart(chart, c, w, h, name) {
  const { kind, labels, series } = chart;
  const values = series.flatMap((s) => s.values);
  const whole = values.every(Number.isInteger);
  const shown = counter(chart.unit, whole);
  const text = (x, y, words, props = {}) => svg("text", { x, y, "text-anchor": "middle", "font-size": 14, fill: c.ink, ...props }, words);
  const tip = (words) => svg("title", {}, words);
  const out = svg("svg", { viewBox: `0 0 ${w} ${h}`, role: "img", "aria-label": `Chart: ${name}` });

  const names = kind === "pie" ? labels : series.length > 1 ? series.map((s) => s.name) : [];
  const wides = names.map((n) => [...n].length * 7.2 + 30);
  let x = Math.max(0, (w - wides.reduce((a, b) => a + b, 0)) / 2);
  names.forEach((n, i) => {
    out.append(svg("rect", { x, y: h - 15, width: 9, height: 9, fill: c.marks[i] }), text(x + 14, h - 6, n, { "text-anchor": "start" }));
    x += wides[i];
  });

  if (kind === "pie") {
    const total = values.reduce((a, b) => a + b, 0), r = (h - 46) / 2, cx = w / 2, cy = r + 8;
    const on = (turn, radius) => [cx + radius * Math.sin(turn * 2 * Math.PI), cy - radius * Math.cos(turn * 2 * Math.PI)].map((n) => n.toFixed(2)).join(" ");
    let from = 0;
    values.forEach((v, i) => {
      const to = Math.min(from + v / total, from + 0.99999), long = to - from > 0.5 ? 1 : 0;
      const d = `M${on(from, r)}A${r} ${r} 0 ${long} 1 ${on(to, r)}L${on(to, r / 2)}A${r / 2} ${r / 2} 0 ${long} 0 ${on(from, r / 2)}Z`;
      out.append(svg("path", { d, fill: c.marks[i], stroke: c.white, "stroke-width": 2 }, tip(`${labels[i]}: ${shown(v)}`)));
      const [tx, ty] = on((from + to) / 2, r * 0.75).split(" ").map(Number);
      if (v) out.append(text(tx, ty + 5, shown(v), { "font-weight": 700, fill: i === 0 || i === 2 ? c.white : c.ink, "pointer-events": "none" }));
      from = to;
    });
    return out;
  }

  let low = Math.min(...values), high = Math.max(...values);
  if (kind === "bar" || low < 0 || high - low > high / 6) low = Math.min(0, low);
  high = Math.max(high, kind === "bar" ? 0 : high);
  const rough = (high - low || 1) / 7, ten = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].map((n) => n * ten).find((n) => n >= rough);
  const bottom = Math.floor(low / step) * step;
  const steps = Math.max(1, Math.ceil((high * 1.04 - bottom) / step - 1e-9));
  const tick = counter(chart.unit, Number.isInteger(step));
  const ticks = Array.from({ length: steps + 1 }, (_, i) => bottom + i * step);
  const left = Math.max(...ticks.map((t) => tick(t).length)) * 7.4 + 12;
  const top = 14, foot = h - (names.length ? 64 : 42), slot = (w - left - 6) / labels.length;
  const y = (v) => foot - ((v - bottom) / (step * steps)) * (foot - top);
  const mid = (i) => left + slot * (i + 0.5);
  for (const t of ticks) {
    out.append(svg("line", { x1: left, x2: w - 6, y1: y(t), y2: y(t), stroke: c.light }), text(left - 8, y(t) + 5, tick(t), { "text-anchor": "end" }));
  }
  labels.forEach((label, i) => wrapLabel(label, slot, 13).forEach((line, n) => out.append(text(mid(i), foot + 18 + n * 15, line, { "font-size": 13 }))));
  const numbers = values.length <= 12;
  const ground = y(Math.max(0, bottom));

  series.forEach((s, n) => {
    if (kind === "line") {
      out.append(svg("polyline", { points: s.values.map((v, i) => `${mid(i)},${y(v)}`).join(" "), fill: "none", stroke: c.marks[n], "stroke-width": 3, "stroke-linejoin": "round" }));
    }
    s.values.forEach((v, i) => {
      const words = `${series.length > 1 ? `${s.name}, ` : ""}${labels[i]}: ${shown(v)}`;
      if (kind === "line") {
        out.append(svg("circle", { cx: mid(i), cy: y(v), r: 5, fill: c.marks[n], stroke: c.white, "stroke-width": 2 }, tip(words)));
        if (numbers) out.append(text(mid(i), y(v) - 11, shown(v)));
      } else {
        const wide = (slot / 1.6) / series.length, at = mid(i) - slot / 3.2 + n * wide;
        out.append(svg("rect", { x: at + 1, y: Math.min(y(v), ground), width: Math.max(1, wide - 2), height: Math.max(1, Math.abs(y(v) - ground)), fill: c.marks[n] }, tip(words)));
        if (numbers) out.append(text(at + wide / 2, v < 0 ? y(v) + 15 : y(v) - 5, shown(v), { "font-size": wide < 30 ? 12 : 14 }));
      }
    });
  });
  out.append(svg("line", { x1: left, x2: w - 6, y1: ground, y2: ground, stroke: c.soft }));
  return out;
}

// ---- the whole presentation ----

/** What is sent for the file: without the lines the user emptied. */
function tidy(deck) {
  const full = (list) => list.map((t) => t.trim()).filter(Boolean);
  const slides = deck.slides.map((s, i) => {
    const out = { ...s, heading: s.heading.trim() || `Slide ${i + 1}`, text: s.text.trim(), points: full(s.points) };
    out.columns = s.columns.map((c) => ({ heading: c.heading.trim() || "-", points: full(c.points) })).filter((c) => c.points.length);
    out.stats = s.stats.filter((x) => (x.value + x.label).trim()).map((x) => ({ value: x.value.trim() || "-", label: x.label.trim() || "-" }));
    if (out.columns.length === 1) out.points.push(...out.columns.pop().points);
    const ready = { columns: out.columns.length, stats: out.stats.length, chart: out.chart, table: out.table.length, quote: out.text, points: out.text || out.points.length };
    if (!DARK.has(s.layout) && !ready[s.layout]) out.layout = ready.points ? "points" : "section";
    return out;
  });
  return { title: deck.title, colour: deck.colour, file: deck.file, slides };
}

const keep = (s) => { try { sessionStorage.setItem(`slides:${s.id}`, JSON.stringify({ ...tidy(s), at: s.at })); } catch { /* full or off: it lasts until a reload */ } };
function kept(s) {
  if (s.ready) return;
  s.ready = true;
  try { Object.assign(s, JSON.parse(sessionStorage.getItem(`slides:${s.id}`))); } catch { /* as Anu made it */ }
  s.at = Math.min(s.at || 0, s.slides.length - 1);
}

export function slides(s, body, ui) {
  const { el } = ui;
  kept(s);
  const stage = el("div", { class: "stage" });
  const strip = el("div", { class: "strip", role: "group", "aria-label": "All slides" });
  const count = el("span", { class: "muted", "aria-live": "polite" });
  const notes = el("textarea", { dir: "auto", rows: "3", maxlength: "1200", oninput: () => { s.slides[s.at].notes = notes.value; later(); } });
  let timer, gone = null;

  const thumb = (i) => {
    const small = drawSlide(ui, s, i);
    small.inert = true;
    return el("button", { type: "button", "aria-label": `Slide ${i + 1}: ${s.slides[i].heading}`, "aria-current": String(i === s.at), onclick: () => show(i) }, small);
  };
  const later = () => {
    clearTimeout(timer);
    timer = setTimeout(() => { strip.children[s.at]?.replaceWith(thumb(s.at)); keep(s); }, 400);
  };
  const edit = {
    typed(face) { // the words being typed stay as they are; only sizes and places follow
      const fresh = drawSlide(ui, s, s.at).firstChild.querySelectorAll("*");
      face.querySelectorAll("*").forEach((node, i) => { if (fresh[i]?.tagName === node.tagName && fresh[i].style.cssText !== node.style.cssText) node.style.cssText = fresh[i].style.cssText; });
      later();
    },
    changed(from, key) {
      edit.focus = { from, key };
      draw();
      const { node } = edit.focus;
      edit.focus = null;
      node?.focus();
      if (node) getSelection().selectAllChildren(node), getSelection().collapseToEnd();
      later();
    },
    lost() { s.file = ""; all(); }, // the photo was deleted in the meantime
  };
  function draw() {
    stage.replaceChildren(drawSlide(ui, s, s.at, edit));
    count.textContent = `${s.at + 1} of ${s.slides.length}`;
    notes.value = s.slides[s.at].notes;
    earlier.disabled = !s.at;
    after.disabled = s.at === s.slides.length - 1;
    remove.disabled = s.slides.length < 2;
    add.disabled = s.slides.length >= 30;
    undo.hidden = !gone;
    photo.hidden = !s.file;
  }
  function all() {
    draw();
    strip.replaceChildren(...s.slides.map((_, i) => thumb(i)));
    keep(s);
  }
  function show(i) {
    clearTimeout(timer);
    strip.children[s.at]?.replaceWith(thumb(s.at)); // with the last words typed
    s.at = (i + s.slides.length) % s.slides.length;
    [...strip.children].forEach((node, n) => node.setAttribute("aria-current", String(n === s.at)));
    draw();
    keep(s);
    const now = strip.children[s.at]; // moves only the strip, not the chat
    strip.scrollTo({ left: now.offsetLeft - strip.offsetLeft - strip.clientWidth / 2 + now.clientWidth / 2, behavior: "smooth" });
  }
  const move = (step) => () => {
    const [slide] = s.slides.splice(s.at, 1);
    s.at += step;
    s.slides.splice(s.at, 0, slide);
    all();
  };
  const tool = (sign, label, onclick) => el("button", { type: "button", class: "secondary with-icon", onclick }, ui.icon(sign), label);
  const earlier = tool("left", "Move earlier", move(-1));
  const after = tool("right", "Move later", move(1));
  const add = tool("plus", "Add slide", () => {
    s.at += 1;
    s.slides.splice(s.at, 0, { layout: "points", heading: "New slide", text: "", points: ["First point"], columns: [], stats: [], chart: null, table: [], source: "", notes: "" });
    all();
  });
  const remove = tool("trash", "Remove", () => {
    gone = { at: s.at, slide: s.slides.splice(s.at, 1)[0] };
    s.at = Math.min(s.at, s.slides.length - 1);
    all();
  });
  const undo = tool("redo", "Undo remove", () => {
    s.at = Math.min(gone.at, s.slides.length);
    s.slides.splice(s.at, 0, gone.slide);
    gone = null;
    all();
  });
  const photo = tool("close", "No photo", () => { s.file = ""; all(); });

  const swatches = el("div", { class: "swatches", role: "group", "aria-label": "Colours" }, Object.entries(COLOURS).map(([name, [dark, , accent]]) => {
    const dot = el("button", { type: "button", "aria-label": name, title: name, "aria-pressed": String(s.colour === name), onclick: () => {
      s.colour = name;
      for (const other of swatches.children) other.setAttribute("aria-pressed", String(other === dot));
      all();
    } });
    dot.style.background = `linear-gradient(135deg, ${dark} 50%, ${accent} 50%)`;
    return dot;
  }));

  const save = el("button", { type: "button", class: "primary with-icon", onclick: async () => {
    save.disabled = true;
    try {
      const reply = await ui.request("POST", "slides", tidy(s));
      const name = s.title.replace(/[\x00-\x1f<>:"/\\|?*]+/g, " ").trim().slice(0, 60) || "slides";
      download(await reply.blob(), `${name}.pptx`);
    } catch (error) {
      ui.toast(error.message);
    } finally {
      save.disabled = false;
    }
  } }, ui.icon("save"), "Download PowerPoint");

  body.append(stage,
    el("div", { class: "pager" }, ui.iconButton("left", "Previous slide", () => show(s.at - 1)), count, ui.iconButton("right", "Next slide", () => show(s.at + 1))),
    strip,
    el("div", { class: "row start" }, save, tool("play", "Present", () => present(ui, s, show)), swatches),
    el("div", { class: "row start" }, add, earlier, after, remove, undo, photo),
    el("label", { class: "under" }, "What to say on this slide", notes),
    el("p", { class: "fine left" }, "Click any words on the slide to change them. In PowerPoint the charts and tables can be edited too."));
  all();
}

/** Fills the screen. Arrow keys, space, a click or a swipe go on; Escape ends it. */
function present(ui, s, show) {
  const { el } = ui;
  const deck = { ...structuredClone(tidy(s)), at: s.at };
  const before = document.activeElement;
  const stage = el("div", { class: "screen" });
  const count = el("span", {});
  const go = (to) => {
    deck.at = Math.max(0, Math.min(deck.slides.length - 1, to));
    stage.replaceChildren(drawSlide(ui, deck, deck.at));
    count.textContent = `${deck.at + 1} / ${deck.slides.length}`;
  };
  const end = () => {
    if (!all.isConnected) return;
    document.removeEventListener("fullscreenchange", left);
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    all.remove();
    show(deck.at);
    before?.focus({ preventScroll: true });
  };
  const left = () => { if (!document.fullscreenElement) end(); };
  const KEYS = { ArrowRight: 1, ArrowDown: 1, PageDown: 1, " ": 1, Enter: 1, ArrowLeft: -1, ArrowUp: -1, PageUp: -1, Backspace: -1 };
  let touch = null, swiped = false;
  const all = el("div", { class: "present", role: "dialog", "aria-modal": "true", "aria-label": s.title, tabindex: "-1",
    onclick: () => { if (!swiped) go(deck.at + 1); swiped = false; },
    onkeydown: (event) => {
      event.stopPropagation();
      if (event.key === "Escape") return end();
      if (event.key === "Tab") { event.preventDefault(); return; }
      const to = event.key === "Home" ? 0 : event.key === "End" ? deck.slides.length - 1 : event.key in KEYS ? deck.at + KEYS[event.key] : null;
      if (to !== null) { event.preventDefault(); go(to); }
    },
    ontouchstart: (event) => { touch = event.touches[0].clientX; swiped = false; },
    ontouchend: (event) => {
      const by = event.changedTouches[0].clientX - touch;
      if (Math.abs(by) > 50) { swiped = true; go(deck.at + (by < 0 ? 1 : -1)); }
    },
  }, stage, el("div", { class: "bar" }, count, ui.iconButton("close", "End", (event) => { event.stopPropagation(); end(); })));
  document.body.append(all);
  go(deck.at);
  all.focus();
  all.requestFullscreen?.().then(() => document.addEventListener("fullscreenchange", left)).catch(() => {}); // a phone may refuse; it still fills the page
}
