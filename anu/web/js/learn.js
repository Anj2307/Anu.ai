// Interactive quizzes, flashcards, flowcharts and games. The server has checked the content.

const progress = new Map(); // card id -> state, so redrawing the chat loses nothing

/** Draws one study card. `ui` holds the helpers of app.js. */
export function learnCard(card, ui) {
  const { el, icon } = ui;
  const make = { quiz, flashcards, flowchart, game: card.kind === "guess" ? guess : match }[card.type];
  const body = el("div");
  const node = el("section", { class: "learn", "aria-label": card.title },
    el("h3", { dir: "auto" }, icon(ICON[card.type]), card.title), body);
  make(card, body, ui);
  return node;
}

const ICON = { quiz: "quiz", flashcards: "cards", flowchart: "flow", game: "game" };

const shuffled = (list) => {
  const out = [...list];
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [out[i], out[j]] = [out[j], out[i]];
  }
  return out;
};

/** Redraws on every change and keeps the keyboard where the user needs it next. */
function screen(card, body, start, view) {
  if (!progress.has(card.id)) progress.set(card.id, start());
  const draw = (moveFocus = true) => {
    body.replaceChildren(...view(progress.get(card.id), draw, () => { progress.set(card.id, start()); draw(); }).filter(Boolean));
    if (moveFocus) body.querySelector("[data-next]")?.focus({ preventScroll: true });
  };
  draw(false);
}

const bar = (el, done, all) => el("progress", { max: String(all), value: String(done), "aria-label": `${done} of ${all} done` });
const primary = (el, label, onclick) => el("button", { type: "button", class: "primary", "data-next": "", onclick }, label);
const secondary = (el, label, onclick) => el("button", { type: "button", class: "secondary", onclick }, label);

/** Adds to the daily review, once. */
const reviewButton = (el, s, keep, title, cards) => el("button", { type: "button", class: "secondary", disabled: s.kept, onclick: async (event) => {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    await keep(title, cards);
    s.kept = true;
    button.textContent = "In your daily review";
  } catch {
    button.disabled = false;
  }
} }, s.kept ? "In your daily review" : "Review daily");

// ---- quiz ----

function quiz(card, body, { el, icon, keep }) {
  const begin = (list) => ({ list, at: 0, picked: null, wrong: [] });
  screen(card, body, () => begin(card.questions), (s, draw, restart) => {
    const total = s.list.length;
    if (s.at === total) {
      const right = total - s.wrong.length;
      return [
        el("p", { class: "score", role: "status" }, `${right} of ${total} right`),
        el("p", { class: "muted" }, right === total ? "Perfect. You know this." : "Go over these once more:"),
        s.wrong.length ? el("ul", {}, s.wrong.map((q) => el("li", { dir: "auto" }, q.question, " ", el("b", {}, q.answer)))) : null,
        el("div", { class: "row" },
          secondary(el, "Start again", restart),
          s.wrong.length ? reviewButton(el, s, keep, card.title, s.wrong.map((q) => ({ front: q.question.slice(0, 300), back: `${q.answer}. ${q.explanation}`.slice(0, 600) }))) : null,
          s.wrong.length ? primary(el, "Practise mistakes", () => { progress.set(card.id, begin(shuffled(s.wrong))); draw(); }) : null),
      ];
    }
    const q = s.list[s.at];
    const answered = s.picked !== null;
    const pick = (option) => {
      s.picked = option;
      if (option !== q.answer) s.wrong.push(q);
      draw();
    };
    return [
      bar(el, s.at + (answered ? 1 : 0), total),
      el("p", { class: "muted" }, `Question ${s.at + 1} of ${total}`),
      el("p", { class: "ask", dir: "auto" }, q.question),
      el("div", { class: "options" }, q.options.map((option, i) => {
        const mark = !answered ? "" : option === q.answer ? "right" : option === s.picked ? "wrong" : "";
        return el("button", { type: "button", dir: "auto", class: mark, disabled: answered, "data-next": i || answered ? undefined : "", onclick: () => pick(option) },
          el("span", {}, option), mark ? icon(mark === "right" ? "check" : "close") : null);
      })),
      answered ? el("p", { class: "note", role: "status", dir: "auto" },
        el("b", {}, s.picked === q.answer ? "Right. " : `The answer is ${q.answer}. `), q.explanation) : null,
      answered ? el("div", { class: "row" },
        primary(el, s.at + 1 < total ? "Next question" : "See my score", () => { s.at++; s.picked = null; draw(); })) : null,
    ];
  });
}

// ---- flashcards ----

function flashcards(card, body, { el, icon, keep }) {
  const all = card.cards.length;
  const save = () => {
    // Tab-separated text is what Anki and Quizlet import.
    const clean = (text) => text.replace(/\s+/g, " ");
    download(new Blob([card.cards.map((c) => `${clean(c.front)}\t${clean(c.back)}`).join("\n")], { type: "text/plain" }), `${card.title}.txt`);
  };
  const start = () => ({ queue: shuffled(card.cards), flipped: false, again: 0 });
  screen(card, body, start, (s, draw, restart) => {
    const exportButton = el("button", { type: "button", class: "secondary", title: "A text file that Anki and Quizlet can import", onclick: save }, "Save for Anki");
    const daily = reviewButton(el, s, keep, card.title, card.cards);
    if (!s.queue.length) {
      return [
        bar(el, all, all),
        el("p", { class: "score", role: "status" }, `All ${all} learned`),
        el("p", { class: "muted" }, s.again ? `You repeated a card ${s.again} ${s.again === 1 ? "time" : "times"}.` : "You knew every card the first time."),
        el("div", { class: "row" }, exportButton, daily, primary(el, "Go again", restart)),
      ];
    }
    const [now, ...rest] = s.queue;
    const next = (known) => {
      s.queue = known ? rest : [...rest, now];
      if (!known) s.again++;
      s.flipped = false;
      draw();
    };
    return [
      bar(el, all - s.queue.length, all),
      el("p", { class: "muted" }, `${s.queue.length} left`),
      el("button", { type: "button", class: `flash ${s.flipped ? "back" : ""}`, "data-next": s.flipped ? undefined : "", onclick: () => { s.flipped = !s.flipped; draw(); } },
        el("span", { dir: "auto", role: "status" }, s.flipped ? now.back : now.front),
        el("small", {}, icon("redo"), s.flipped ? "Show the front" : "Show the answer")),
      el("div", { class: "row" }, s.flipped ? [secondary(el, "Still learning", () => next(false)), primary(el, "I know it", () => next(true))] : [exportButton, daily]),
    ];
  });
}

// ---- games ----

function match(card, body, { el, icon }) {
  const start = () => ({
    terms: shuffled(card.pairs), clues: shuffled(card.pairs), done: new Set(), pick: null, miss: null, misses: 0, since: 0,
  });
  screen(card, body, start, (s, draw, restart) => {
    const won = s.done.size === card.pairs.length;
    const choose = (side, pair) => {
      s.since ||= Date.now();
      s.miss = null;
      if (!s.pick || s.pick.side === side) s.pick = s.pick?.pair === pair ? null : { side, pair };
      else {
        if (s.pick.pair === pair) s.done.add(pair);
        else { s.miss = { [s.pick.side]: s.pick.pair, [side]: pair }; s.misses++; }
        s.pick = null;
      }
      if (s.done.size === card.pairs.length) s.seconds = Math.round((Date.now() - s.since) / 1000);
      draw();
    };
    const column = (side, list, key) => el("div", {}, list.map((pair) => {
      const done = s.done.has(pair);
      const picked = s.pick?.side === side && s.pick.pair === pair;
      return el("button", {
        type: "button", dir: "auto", disabled: done, "aria-pressed": String(picked),
        class: done ? "right" : s.miss?.[side] === pair ? "wrong" : "",
        "data-next": picked || (!s.pick && !done && side === "term") ? "" : undefined, onclick: () => choose(side, pair),
      }, el("span", {}, pair[key]), done ? icon("check") : null);
    }));
    return [
      bar(el, s.done.size, card.pairs.length),
      el("p", { class: won ? "score" : "muted", role: "status" }, won
        ? `Done in ${s.seconds} seconds with ${s.misses} ${s.misses === 1 ? "mistake" : "mistakes"}`
        : s.miss ? "Not a pair. Try again." : "Pick a term, then its meaning."),
      el("div", { class: "options pairs" }, column("term", s.terms, "term"), column("clue", s.clues, "clue")),
      won ? el("div", { class: "row" }, primary(el, "Play again", restart)) : null,
    ];
  });
}

// Letters as people see them, so Hindi or Tamil letters keep their vowel signs.
const letters = (text) => "Segmenter" in Intl
  ? [...new Intl.Segmenter(undefined, { granularity: "grapheme" }).segment(text)].map((s) => s.segment) : [...text];
// Hindi words with a chandrabindu are often typed with a plain dot instead.
const plain = (text) => text.normalize("NFKC").toLowerCase().replace(/\u0901/g, "\u0902").replace(/[^\p{L}\p{M}\p{N}]/gu, "");

function guess(card, body, { el }) {
  const LIVES = 3;
  const start = () => ({ list: shuffled(card.pairs), at: 0, shown: 0, lives: LIVES, points: 0, over: "", note: "" });
  screen(card, body, start, (s, draw, restart) => {
    const total = s.list.length;
    if (s.at === total) {
      return [
        el("p", { class: "score", role: "status" }, `${s.points} of ${total * 3} points`),
        el("p", { class: "muted" }, "3 points for each word, less 1 for every hint or wrong try."),
        el("div", { class: "row" }, primary(el, "Play again", restart)),
      ];
    }
    const { term, clue } = s.list[s.at];
    const signs = letters(term);
    const reveal = s.over ? signs.length : s.shown;
    let seen = 0;
    const blanks = signs.map((sign) => {
      if (!plain(sign)) return el("span", { class: "gap" }, sign);
      return el("span", {}, seen++ < reveal ? sign : "\u00a0");
    });
    const hidden = signs.filter(plain).length - s.shown;
    const lose = (note) => {
      s.lives--;
      s.note = note;
      if (!s.lives) s.over = "lost";
    };
    const input = el("input", { "aria-label": "Your answer", placeholder: "Type the word", autocomplete: "off", dir: "auto", "data-next": "" });
    const check = (event) => {
      event.preventDefault();
      if (!plain(input.value)) return;
      if (plain(input.value) === plain(term)) {
        s.over = "won";
        s.points += s.lives;
      } else lose(`"${input.value.trim()}" is not it.`);
      draw();
    };
    return [
      bar(el, s.at + (s.over ? 1 : 0), total),
      el("p", { class: "muted" }, `Word ${s.at + 1} of ${total}, ${s.points} ${s.points === 1 ? "point" : "points"}`),
      el("p", { class: "ask", dir: "auto" }, clue),
      el("p", { class: "blanks", dir: "auto", "aria-label": s.over ? term : `${signs.filter(plain).length} letters` }, blanks),
      el("p", { class: "note", role: "status" }, s.over === "won" ? "Right." : s.over ? `It was ${term}.` : s.note || `${s.lives} tries left`),
      s.over
        ? el("div", { class: "row" }, primary(el, s.at + 1 < total ? "Next word" : "See my points", () => {
          Object.assign(s, { at: s.at + 1, shown: 0, lives: LIVES, over: "", note: "" });
          draw();
        }))
        : el("form", { class: "inline", onsubmit: check }, input,
          hidden > 1 && s.lives > 1 ? secondary(el, "Hint", () => { s.shown++; lose("The next letter is shown."); draw(); }) : null,
          el("button", { class: "primary" }, "Check")),
    ];
  });
}

// ---- flowchart ----

const LINE = 19;
const GAP_X = 34;
const GAP_Y = 58;
const pen = document.createElement("canvas").getContext("2d");

function wrap(text, width) {
  pen.font = '14px "Segoe UI", system-ui, sans-serif';
  const lines = [""];
  for (const word of text.split(/\s+/).flatMap((w) => (pen.measureText(w).width > width ? w.match(/.{1,14}/gsu) : [w]))) {
    const joined = lines.at(-1) ? `${lines.at(-1)} ${word}` : word;
    if (lines.at(-1) && pen.measureText(joined).width > width) lines.push(word);
    else lines[lines.length - 1] = joined;
  }
  return lines;
}

/** Places steps in rows: each one below everything that leads to it. */
function arrange(card) {
  const nodes = new Map(card.steps.map((s) => {
    const wide = s.kind === "decision";
    const lines = wrap(s.text, wide ? 118 : 150);
    const width = wide ? 216 : 182;
    return [s.id, { ...s, lines, width, height: lines.length * LINE + (wide ? 62 : 24), row: 0, out: [] }];
  }));
  const links = card.links.map((l) => ({ ...l, from: nodes.get(l.source), to: nodes.get(l.target) }));
  for (const link of links) link.from.out.push(link);

  // A link to a step that is still being explored closes a loop.
  const state = new Map();
  const order = [];
  const visit = (node) => {
    state.set(node, "open");
    for (const link of node.out) {
      if (state.get(link.to) === "open") link.loop = true;
      else if (!state.has(link.to)) visit(link.to);
    }
    state.set(node, "done");
    order.unshift(node);
  };
  const entered = new Set(links.map((l) => l.to));
  const all = [...nodes.values()];
  for (const node of [...all.filter((n) => n.kind === "start"), ...all.filter((n) => !entered.has(n)), ...all]) if (!state.has(node)) visit(node);
  for (const node of order) for (const link of node.out) if (!link.loop) link.to.row = Math.max(link.to.row, node.row + 1);

  const rows = [];
  const place = (node) => (rows[node.row] ||= []).push(node);
  order.forEach(place);
  // Long links get a free lane in every row they cross.
  for (const link of links) {
    link.via = [];
    if (link.loop) continue;
    for (let row = link.from.row + 1; row < link.to.row; row++) {
      const lane = { row, width: 14, height: 0, lane: true };
      link.via.push(lane);
      place(lane);
    }
  }
  const above = new Map();
  const below = new Map();
  const join = (a, b) => {
    above.set(b, [...(above.get(b) || []), a]);
    below.set(a, [...(below.get(a) || []), b]);
  };
  for (const link of links.filter((l) => !l.loop)) [link.from, ...link.via, link.to].reduce((a, b) => { join(a, b); return b; });

  const spread = (row) => {
    let x = -(row.reduce((sum, n) => sum + n.width + GAP_X, -GAP_X)) / 2;
    for (const node of row) { node.x = x + node.width / 2; x += node.width + GAP_X; }
  };
  rows.forEach(spread);
  // Sorting each row by its neighbours' positions removes most crossings.
  for (let sweep = 0; sweep < 6; sweep++) {
    const down = sweep % 2 === 0;
    for (const row of down ? rows : [...rows].reverse()) {
      const aim = new Map(row.map((n) => {
        const near = (down ? above : below).get(n);
        return [n, near ? near.reduce((sum, m) => sum + m.x, 0) / near.length : n.x];
      }));
      row.sort((a, b) => aim.get(a) - aim.get(b));
      spread(row);
    }
  }
  let y = 10;
  for (const row of rows) {
    const height = Math.max(...row.map((n) => n.height));
    for (const node of row) Object.assign(node, { y: y + height / 2, top: y, bottom: y + height });
    y += height + GAP_Y;
  }
  // A loop runs up the right side. If a step is in its way, it goes around it.
  for (const row of rows) for (const node of row) node.blocked = row.some((n) => !n.lane && n.x > node.x);
  const under = links.some((l) => l.loop && l.from.blocked && l.from.row === rows.length - 1);
  return { nodes: all, links: [...links.filter((l) => !l.loop), ...links.filter((l) => l.loop)], height: y - GAP_Y + (under ? 34 : 10) };
}

function svg(tag, props, ...children) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(props)) node.setAttribute(key, value);
  node.append(...children);
  return node;
}

function drawChart(card) {
  const { nodes, links, height } = arrange(card);
  let left = Math.min(...nodes.map((n) => n.x - n.width / 2));
  let right = Math.max(...nodes.map((n) => n.x + n.width / 2));
  const arrow = `arrow-${card.id}`;
  const lines = [];
  const labels = [];
  for (const link of links) {
    const { from, to } = link;
    let path;
    let at;
    if (link.loop) {
      right += 26;
      const leave = from.blocked ? from.bottom + 20 : from.y;
      const enter = to.blocked ? to.top - 22 : to.y;
      const turn = enter < leave ? 10 : -10;
      path = (from.blocked ? `M${from.x} ${from.y + from.height / 2}V${leave - 10}Q${from.x} ${leave} ${from.x + 10} ${leave}` : `M${from.x + from.width / 2} ${leave}`)
        + `H${right - 10}Q${right} ${leave} ${right} ${leave - turn}V${enter + turn}Q${right} ${enter} ${right - 10} ${enter}`
        + (to.blocked ? `H${to.x + 10}Q${to.x} ${enter} ${to.x} ${enter + 8}V${to.y - to.height / 2 - 7}` : `H${to.x + to.width / 2 + 7}`);
      at = from.blocked ? [from.x + 14, leave - 6] : [from.x + from.width / 2 + 16, leave - 8];
    } else {
      const points = [[from.x, from.y + from.height / 2], ...link.via.flatMap((v) => [[v.x, v.top], [v.x, v.bottom]]), [to.x, to.y - to.height / 2 - 7]];
      path = `M${points[0].join(" ")}`;
      for (let i = 1; i < points.length; i++) {
        const [[ax, ay], [bx, by]] = [points[i - 1], points[i]];
        path += `C${ax} ${(ay + by) / 2} ${bx} ${(ay + by) / 2} ${bx} ${by}`;
      }
      at = [(points[0][0] + points[1][0]) / 2, (points[0][1] + points[1][1]) / 2 + 4];
      for (const [x] of points) { left = Math.min(left, x - 7); right = Math.max(right, x + 7); }
    }
    lines.push(svg("path", { d: path, class: "link", "marker-end": `url(#${arrow})` }));
    if (link.label) labels.push(svg("text", { x: at[0], y: at[1], class: link.loop ? "label" : "label mid" }, link.label));
  }
  const boxes = nodes.map((n) => {
    const [w, h] = [n.width / 2, n.height / 2];
    const shape = n.kind === "decision"
      ? svg("path", { d: `M${n.x} ${n.y - h}L${n.x + w} ${n.y}L${n.x} ${n.y + h}L${n.x - w} ${n.y}Z` })
      : svg("rect", { x: n.x - w, y: n.y - h, width: n.width, height: n.height, rx: n.kind === "step" ? 10 : h });
    const first = n.y - ((n.lines.length - 1) * LINE) / 2 + 5;
    return svg("g", { class: `box ${n.kind}` }, shape, ...n.lines.map((line, i) => svg("text", { x: n.x, y: first + i * LINE, class: "mid" }, line)));
  });
  const width = Math.ceil(right - left + 20);
  const tip = svg("marker", { id: arrow, viewBox: "0 0 10 10", refX: 2, refY: 5, markerWidth: 7, markerHeight: 7, orient: "auto-start-reverse" },
    svg("path", { d: "M0 0L10 5L0 10z", class: "tip" }));
  return svg("svg", {
    viewBox: `${Math.floor(left - 10)} 0 ${width} ${Math.ceil(height)}`, width, height: Math.ceil(height),
    role: "img", "aria-label": `Flowchart: ${asText(card)}`,
  }, svg("defs", {}, tip), ...lines, ...boxes, ...labels);
}

function asText(card) {
  const name = new Map(card.steps.map((s) => [s.id, s.text]));
  return card.links.map((l) => `${name.get(l.source)}${l.label ? ` (${l.label})` : ""} to ${name.get(l.target)}`).join("; ");
}

/** The same chart as Mermaid code, which GitHub, Notion and others can draw. */
export function asMermaid(card) {
  const id = new Map(card.steps.map((s, i) => [s.id, `s${i + 1}`]));
  const safe = (text) => `"${text.replace(/"/g, "#quot;")}"`;
  const shape = { start: ["([", "])"], end: ["([", "])"], decision: ["{", "}"], step: ["[", "]"] };
  return ["flowchart TD",
    ...card.steps.map((s) => `  ${id.get(s.id)}${shape[s.kind][0]}${safe(s.text)}${shape[s.kind][1]}`),
    ...card.links.map((l) => `  ${id.get(l.source)} -->${l.label ? `|${safe(l.label)}|` : ""} ${id.get(l.target)}`)].join("\n");
}

function flowchart(card, body, { el, icon, copy, toast }) {
  const chart = drawChart(card);
  const save = async () => {
    try {
      download(await toPng(chart), `${card.title}.png`);
    } catch {
      toast("The picture could not be made.");
    }
  };
  body.append(el("div", { class: "chart", tabindex: "0", role: "group", "aria-label": "Flowchart, scroll to see all of it" }, chart),
    el("div", { class: "row" },
      el("button", { type: "button", class: "secondary", title: "For GitHub, Notion and other tools that draw Mermaid", onclick: () => copy(asMermaid(card)) }, "Copy as Mermaid"),
      el("button", { type: "button", class: "primary with-icon", onclick: save }, icon("save"), "Save picture")));
}

async function toPng(chart) {
  // The file has no style sheet, so the colours in use are written into a copy.
  const twin = chart.cloneNode(true);
  const originals = chart.querySelectorAll("*");
  twin.querySelectorAll("*").forEach((node, i) => {
    const style = getComputedStyle(originals[i]);
    for (const name of ["fill", "stroke", "stroke-width", "font-size", "font-weight", "font-family", "text-anchor", "paint-order"]) node.setAttribute(name, style.getPropertyValue(name));
  });
  twin.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  const url = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(twin)], { type: "image/svg+xml" }));
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    const canvas = document.createElement("canvas");
    canvas.width = image.width * 2;
    canvas.height = image.height * 2;
    const paper = canvas.getContext("2d");
    paper.fillStyle = getComputedStyle(chart.parentNode).backgroundColor;
    paper.fillRect(0, 0, canvas.width, canvas.height);
    paper.drawImage(image, 0, 0, canvas.width, canvas.height);
    return await new Promise((done, fail) => canvas.toBlob((blob) => (blob ? done(blob) : fail(new Error("empty"))), "image/png"));
  } finally {
    URL.revokeObjectURL(url);
  }
}

function download(blob, name) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = name.replace(/[\\/:*?"<>|]/g, "");
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
}
