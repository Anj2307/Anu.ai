// The web client. No framework and no build step.

import { artifactCard, closePanel, exportAs, FORMATS } from "./artifacts.js";
import { learnCard } from "./learn.js";
import { createCard, CREATED } from "./create.js";
import { flightsCard } from "./flights.js";
import { ownLook, SEASONS, seasonNow, showLook } from "./seasons.js";
import { usagePanel } from "./usage.js";
import { modelsPanel } from "./keys.js";
import { checkReview, openReview } from "./review.js";
import { askToNotify, notify, notifying, notifyReply } from "./notify.js";

const $ = (id) => document.getElementById(id);
const PATHS = {
  panel: "M4 5h16v14H4zM10 5v14",
  pen: "M4 20h4L19 9l-4-4L4 16zM13 7l4 4",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM16 16l4 4",
  gear: "M4 7h9M17 7h3M4 17h3M11 17h9M15 9a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM9 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4z",
  share: "M12 15V4M8 8l4-4 4 4M5 13v6h14v-6",
  dots: "M5 12h.01M12 12h.01M19 12h.01",
  down: "M12 5v14M6 13l6 6 6-6",
  chevron: "M6 9l6 6 6-6",
  left: "M15 6l-6 6 6 6",
  right: "M9 6l6 6-6 6",
  idea: "M9 18h6M10 21h4M12 3a6 6 0 0 0-4 10c1 1 1 2 1 3h6c0-1 0-2 1-3a6 6 0 0 0-4-10z",
  spark: "M12 3l2 6 6 2-6 2-2 6-2-6-6-2 6-2zM19 16v5M16.5 18.5h5",
  mail: "M3 6h18v12H3zM3 7l9 7 9-7",
  reply: "M9 14L4 9l5-5M4 9h10a6 6 0 0 1 6 6v4",
  up: "M12 19V5M6 11l6-6 6 6",
  stop: "M7 7h10v10H7z",
  plus: "M12 5v14M5 12h14",
  mic: "M12 14a3 3 0 0 0 3-3V6a3 3 0 0 0-6 0v5a3 3 0 0 0 3 3zM6 11a6 6 0 0 0 12 0M12 17v3",
  copy: "M9 9h11v11H9zM5 15H4V4h11v1",
  redo: "M20 11a8 8 0 1 0-2 6M20 5v6h-6",
  good: "M7 11v9H4v-9zM7 11l4-7c2 0 2 2 2 3v3h6l-2 10H7",
  bad: "M7 13V4H4v9zM7 13l4 7c2 0 2-2 2-3v-3h6L17 4H7",
  sound: "M4 10v4h4l5 4V6L8 10zM17 9a4 4 0 0 1 0 6",
  pin: "M9 4h6l-1 6 3 3H7l3-3zM12 13v7",
  box: "M4 5h16v4H4zM6 9v10h12V9M10 13h4",
  trash: "M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13",
  save: "M12 4v11M8 11l4 4 4-4M5 19h14",
  close: "M6 6l12 12M18 6L6 18",
  check: "M5 12l5 5 9-10",
  clock: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2",
  play: "M8 5l11 7-11 7z",
  pause: "M8 5v14M16 5v14",
  folder: "M3 6h7l2 2h9v11H3z",
  branch: "M7 4v16M7 14c8 0 10-3 10-8M14 8l3-3 3 3",
  file: "M7 3h7l4 4v14H7zM14 3v4h4",
  verify: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM16 16l5 5M8 11l2 2 4-4",
  shield: "M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6zM9 12l2 2 4-4",
  learn: "M3 9l9-4 9 4-9 4zM7 11v5c3 2 7 2 10 0v-5M21 9v6",
  quiz: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM9.5 9.5a2.5 2.5 0 1 1 3.6 2.2c-.8.4-1.1.8-1.1 1.8M12 16.5h.01",
  cards: "M8 8h12v12H8zM5 16H4V4h12v1",
  flow: "M9 3h6v5H9zM3 16h6v5H3zM15 16h6v5h-6zM12 8v4M6 16v-4h12v4",
  game: "M8 7h8a5 5 0 0 1 5 6l-1 4c-1 2-3 1-4-1l-1-1H9l-1 1c-1 2-3 3-4 1l-1-4a5 5 0 0 1 5-6zM8 10v3M6.5 11.5h3M16 11.5h.01",
  tone: "M4 5h16v11H11l-5 4v-4H4zM9 9.5h.01M15 9.5h.01M9 12.5c2 1.5 4 1.5 6 0",
  letters: "M5 7V5h14v2M12 5v14M9 19h6",
  palette: "M12 3a9 9 0 1 0 0 18c2 0 2-2 1-3-1-2 0-3 2-3h3c2 0 3-1 3-3 0-5-4-9-9-9zM7.5 12h.01M9 8h.01M14 7h.01M17 10.5h.01",
  slides: "M3 4h18M4 4v11h16V4M12 15v3M8 21l4-3 4 3M8 12v-2M12 12V8M16 12V9",
  image: "M4 5h16v14H4zM4 16l5-5 4 4 2-2 5 4M15 9h.01",
};

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  for (const [k, v] of Object.entries({
    fill: "none", stroke: "currentColor", "stroke-width": name === "dots" ? 3 : 1.8,
    "stroke-linecap": "round", "stroke-linejoin": "round",
  })) svg.setAttribute(k, v);
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", PATHS[name]);
  svg.append(path);
  return svg;
}

/** Build an element. Children are inserted as text, never as HTML. */
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node && typeof value !== "string") node[key] = value;
    else node.setAttribute(key === "class" ? "class" : key, value);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined));
  return node;
}

const iconButton = (name, label, onclick, cls = "") =>
  el("button", { type: "button", class: `icon ${cls}`, "aria-label": label, title: label, onclick }, icon(name));

let toastTimer;
function toast(text) {
  // A popover opened last sits above everything, including an open dialog.
  $("toast").hidePopover();
  $("toast").textContent = text;
  $("toast").showPopover();
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("toast").hidePopover(), 3000);
}

// ---- server ----

async function request(method, path, body) {
  const isForm = body instanceof FormData;
  let reply;
  try {
    reply = await fetch(`/api/${path}`, {
      method,
      headers: body && !isForm ? { "Content-Type": "application/json" } : {},
      body: isForm ? body : body && JSON.stringify(body),
    });
  } catch {
    throw new Error("Anu cannot be reached. Check your connection.");
  }
  if (reply.ok) return reply;
  const detail = (await reply.json().catch(() => ({}))).detail;
  if (reply.status === 401 && state.me) return showAuth(), new Promise(() => {});
  const error = new Error(typeof detail === "string" ? detail : "That did not work.");
  error.status = reply.status;
  throw error;
}
const api = async (...args) => (await request(...args)).json();

/** Run a UI action and show its error, if any, as a toast. */
const guard = (fn) => async (...args) => {
  try {
    return await fn(...args);
  } catch (error) {
    toast(error.message);
  }
};

// ---- state ----

const state = {
  me: null, chats: [], next: null, chat: null, messages: [],
  live: new Map(), // chat id -> reply being streamed
  opened: new Set(), // ids of replies whose thinking is unfolded
  make: "", quote: "", uploads: [], view: 0, project: null, projects: [],
};
const streaming = () => state.chat && state.live.has(state.chat.id);

// ---- Markdown ----

// Images become links: loading one could leak the chat to another site.
marked.use({ renderer: {
  image({ href, text }) {
    const link = document.createElement("a");
    link.setAttribute("href", href);
    link.textContent = text || "image";
    return link.outerHTML;
  },
} });

function renderMarkdown(target, text) {
  const html = marked.parse(text, { gfm: true, breaks: true });
  target.innerHTML = DOMPurify.sanitize(html, {
    FORBID_TAGS: ["style", "form", "input", "button", "img", "svg", "math"],
    FORBID_ATTR: ["style", "id"],
  });
  for (const a of target.querySelectorAll("a")) {
    a.target = "_blank";
    a.rel = "noopener noreferrer";
  }
}

/** Where the last finished paragraph ends, looking from `from`. Never inside a code block. */
function finishedUpTo(text, from) {
  let end = from, fence = "", blank = false;
  for (let at = from; at < text.length;) {
    const stop = text.indexOf("\n", at);
    if (stop < 0 && !blank) break;
    const line = text.slice(at, stop < 0 ? text.length : stop);
    // An indented line may still belong to the list above it.
    if (blank && !fence && /^\S/.test(line)) end = at;
    if (stop < 0) break;
    const mark = line.match(/^\s*(```+|~~~+)/)?.[1];
    if (mark) fence = !fence ? mark : mark.startsWith(fence) ? "" : fence;
    blank = !line.trim();
    at = stop + 1;
  }
  return end;
}

/** Writes text that grows. Finished paragraphs are left alone, so long replies stay smooth. */
function growing(target) {
  const tail = el("div", { class: "part" });
  target.append(tail);
  let fixed = 0;
  return (text) => {
    const end = finishedUpTo(text, fixed);
    if (end > fixed) {
      const part = el("div", { class: "part" });
      renderMarkdown(part, text.slice(fixed, end));
      tail.before(part);
      fixed = end;
    }
    renderMarkdown(tail, text.slice(fixed));
    return tail;
  };
}

function decorateCode(target) {
  for (const code of target.querySelectorAll("pre > code")) {
    const lang = (code.className.match(/language-([\w+#-]+)/) || [])[1] || "";
    if (code.textContent.length < 50000) {
      if (lang && hljs.getLanguage(lang)) {
        code.innerHTML = hljs.highlight(code.textContent, { language: lang }).value;
      } else if (!lang) {
        code.innerHTML = hljs.highlightAuto(code.textContent).value;
      }
    }
    const copyButton = el("button", { type: "button", onclick: () => copy(code.textContent) }, "Copy");
    code.parentElement.prepend(el("div", { class: "code-bar" }, el("span", {}, lang || "code"), copyButton));
  }
}

async function copy(text) {
  try {
    await navigator.clipboard.writeText(text);
    toast("Copied");
  } catch {
    toast("The browser did not allow copying.");
  }
}

// ---- messages ----

function fileChip(file, onremove) {
  const url = `/api/files/${file.id}`;
  const body = file.kind === "image" && file.id
    ? el("img", { src: url, alt: file.name })
    : [file.id ? icon("file") : el("span", { class: "spin" }), el("span", {}, file.name)];
  if (onremove) return el("div", { class: "file" }, body, iconButton("close", `Remove ${file.name}`, onremove));
  return el("a", { class: "file", href: url, target: "_blank" }, body);
}

function userMessage(m) {
  const node = el("article", { class: "msg user" });
  if (m.files?.length) node.append(el("div", { class: "attachments" }, m.files.map((f) => fileChip(f))));
  if (m.content) {
    // A follow-up starts with the quoted part, each line marked with ">".
    const [, quoted, text] = m.content.match(/^((?:> .*\n)+)\n([\s\S]*)$/) || [null, "", m.content];
    node.append(el("div", { class: "bubble", dir: "auto" },
      quoted ? el("blockquote", {}, quoted.replace(/^> /gm, "").trim()) : null, text));
  }
  if (m.id) {
    node.append(el("div", { class: "actions" }, ...[
      iconButton("copy", "Copy", () => copy(m.content)),
      m.content ? iconButton("save", "Save as prompt", guard(async () => {
        await api("POST", "prompts", { text: m.content.slice(0, 8000) });
        toast("Saved. Type / to use it again.");
      })) : null,
      iconButton("pen", "Edit", () => editMessage(node, m))].filter(Boolean)));
  }
  return node;
}

function editMessage(node, m) {
  if (streaming()) return toast("Wait for the reply to finish.");
  const box = el("textarea", { "aria-label": "Edit message" });
  box.value = m.content;
  const send = () => {
    const text = box.value.trim();
    if (!text) return;
    const at = state.messages.indexOf(m);
    state.messages = [...state.messages.slice(0, at), { role: "user", content: text, files: m.files }];
    reply({ action: "edit", text, message_id: m.id });
  };
  node.replaceChildren(el("div", { class: "edit" }, box, el("div", { class: "row" },
    el("button", { type: "button", class: "secondary", onclick: () => redraw(m, false, node) }, "Cancel"),
    el("button", { type: "button", class: "primary", onclick: send }, "Send"))));
  box.focus();
}

const STUDY = new Set(["quiz", "flashcards", "flowchart", "game"]);
const helpers = () => ({ el, icon, iconButton, copy, toast, request, renderMarkdown });

/** Puts words in the message box for the user to change and send. */
function suggest(text) {
  $("input").value = text;
  resizeInput();
  $("input").focus();
}

/** Any reply can be kept as a file. */
function saveMenu(anchor, content) {
  const title = (state.chat?.title && state.chat.title !== "New chat" ? state.chat.title : "Anu reply");
  openMenu(anchor, ["pdf", "docx", ...(/^\|.*\|\s*$/m.test(content) ? ["xlsx"] : []), "md"].map((format) =>
    ["save", `Download as ${FORMATS[format]}`, () => exportAs(helpers(), { title, content }, format)]));
}

const reviewing = () => openReview({ el, api, guard, openDialog, when, refresh: watchReview }).catch((error) => toast(error.message));
function watchReview() {
  if (state.me) checkReview({ $, api, notify, open: reviewing, email: state.me.email });
}

/** Puts flashcards, or the questions someone got wrong, in the daily review. */
async function keepCards(title, cards) {
  const { added, already } = await api("POST", "review", { title, cards }).catch((error) => { toast(error.message); throw error; });
  toast(added ? `${added} card${added === 1 ? "" : "s"} added. Open Daily review to start.` : `${already === 1 ? "It is" : "They are"} already in your daily review.`);
  watchReview();
}

// A card someone is using is kept, so a redraw does not undo what they did or typed.
const inUse = new Map();

function drawCard(card) {
  if (!STUDY.has(card.type) && !CREATED.has(card.type) && card.type !== "flights") return newCard(card);
  const key = JSON.stringify(card);
  if (!inUse.has(key)) inUse.set(key, newCard(card));
  return inUse.get(key);
}

function newCard(card) {
  if (card.type === "image") return picture(card);
  if (card.type === "gallery") return gallery(card);
  if (card.type === "flights") return flightsCard(card, { el, api, toast });
  if (card.type === "artifact") return artifactCard(card, helpers());
  if (CREATED.has(card.type)) return createCard(card, { ...helpers(), suggest });
  return STUDY.has(card.type) ? learnCard(card, { el, icon, copy, toast, keep: keepCards }) : null;
}

function picture(card) {
  if (!card.file) return el("p", { class: "muted" }, "This image was deleted.");
  const src = `/api/files/${card.file}`;
  const node = el("figure", { class: "picture" });
  const img = el("img", { src, alt: card.prompt, onerror: () => node.replaceChildren(el("p", { class: "muted" }, "This image was deleted.")) });
  // A picture changes the height of the page only once it has loaded.
  const follow = nearBottom();
  img.addEventListener("load", () => { if (follow && node.isConnected) toBottom(); });
  node.append(el("a", { href: src, target: "_blank", title: "Open full size" }, img),
    el("figcaption", {},
      el("a", { class: "icon", href: src, download: card.name, "aria-label": "Download image", title: "Download" }, icon("save")),
      iconButton("copy", "Copy the description", () => copy(card.prompt)),
      state.me?.image_editing ? iconButton("pen", "Change this image", () => { setMake("image", "Say what to change"); $("input").focus(); }) : null));
  return node;
}

/** Pictures found on the web. Each one opens the page it came from. */
function gallery(card) {
  return el("figure", { class: "gallery" },
    el("div", {}, card.images.map((image) => {
      const link = el("a", { href: image.page, target: "_blank", rel: "noopener noreferrer", title: image.title },
        el("img", { src: image.thumb, alt: image.title, loading: "lazy", referrerpolicy: "no-referrer", onerror: () => link.remove() }),
        el("span", {}, image.source));
      return link;
    })),
    el("figcaption", {}, `Pictures from the web: ${card.query}`));
}

// The keys are the same as in anu/agent/styles.py.
const REASONS = { long: "Too long", short: "Too short", wrong: "Not correct", off: "Not what I asked", unclear: "Hard to follow" };

function askWhy(anchor, m) {
  openMenu(anchor, Object.entries(REASONS).map(([why, label]) => ["bad", label, guard(async () => {
    await api("POST", `messages/${m.id}/feedback`, { value: -1, why });
    toast("Thanks. Anu takes this into account.");
  })]));
}

/** Draws a message again after it changed. */
function redraw(m, last, node) {
  drawn.delete(m);
  const fresh = messageNode(m, last);
  node.replaceWith(fresh);
  return fresh;
}

const VERDICTS = { right: "Looks right", mostly: "Mostly right", wrong: "Found a mistake", unsure: "Could not be sure" };

/** What another model said about a reply. */
function opinion(check) {
  return el("aside", { class: `opinion ${check.verdict}`, "aria-label": "Second opinion" },
    el("b", {}, icon({ right: "check", wrong: "close" }[check.verdict] || "quiz"), VERDICTS[check.verdict]),
    el("ul", {}, check.points.map((point) => el("li", { dir: "auto" }, point))),
    el("small", { class: "muted" }, `${check.same ? "Checked again by the same model" : "Checked by another model"}${check.model ? `, ${check.model}` : ""}. It can be wrong too.`));
}

function assistantMessage(m, last) {
  const node = el("article", { class: "msg" });
  if (m.trail?.length) {
    const box = thinkingBox(m.trail, state.opened.has(m.id), () => state.opened[box.node.open ? "add" : "delete"](m.id));
    box.took(m.seconds);
    node.append(box.node);
  }
  if (m.content) {
    const body = el("div", { class: "md" });
    renderMarkdown(body, m.content);
    decorateCode(body);
    node.append(body);
  }
  node.append(...(m.cards || []).map(drawCard).filter(Boolean));
  if (m.cards?.some((c) => c.type === "task")) {
    node.append(el("button", { type: "button", class: "secondary", onclick: () => openTasks() }, "View tracking and tasks"));
  }
  if (m.error) node.append(el("p", { class: "problem" }, m.error));
  if (m.stopped) node.append(el("p", { class: "muted" }, "You stopped this reply."));
  if (!m.id) return node;
  if (m.content && m.sources) {
    node.append(el("p", { class: "from muted" }, m.sources.length ? `From: ${m.sources.join(", ")}`
      : "From: the model's own knowledge and this chat",
    m.hidden?.length ? el("span", { class: "shielded", title: "The model got stand-ins instead. Change this in Settings > Security." },
      icon("shield"), `Hidden from the model: ${m.hidden.join(", ")}`) : null));
  }
  if (m.check) node.append(opinion(m.check));
  const secondOpinion = guard(async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    button.classList.add("busy");
    toast("Another model is checking this answer.");
    try {
      m.check = await api("POST", `messages/${m.id}/check`);
      redraw(m, last, node);
    } finally {
      button.disabled = false;
      button.classList.remove("busy");
    }
  });
  const rate = (value) => guard(async () => {
    const next = m.feedback === value ? 0 : value;
    await api("POST", `messages/${m.id}/feedback`, { value: next });
    m.feedback = next;
    const fresh = redraw(m, last, node);
    if (next === -1) askWhy(fresh.querySelector("[aria-label='Bad reply']"), m);
  });
  node.append(el("div", { class: "actions" },
    m.content ? iconButton("copy", "Copy", () => copy(m.content)) : null,
    iconButton("good", "Good reply", rate(1), m.feedback === 1 ? "on" : ""),
    iconButton("bad", "Bad reply", rate(-1), m.feedback === -1 ? "on" : ""),
    m.content ? iconButton("verify", "Second opinion: let another model check this", secondOpinion) : null,
    m.content ? iconButton("save", "Download this reply", (event) => saveMenu(event.currentTarget, m.content)) : null,
    m.content && canSpeak ? iconButton("sound", "Read aloud", () => speak(m.content)) : null,
    iconButton("branch", "Branch from here", guard(async () => {
      const branch = await api("POST", `chats/${state.chat.id}/branch`, { message_id: m.id });
      await openChat(branch.id);
      loadChats();
      toast("This is a copy. The original chat is unchanged.");
    })),
    last ? iconButton("redo", "Try again", () => {
      while (state.messages.at(-1)?.role !== "user") state.messages.pop();
      reply({ action: "regenerate" });
    }) : null));
  return node;
}

// Messages that did not change stay on the page, so long chats remain quick.
const drawn = new WeakMap(); // message -> { node, last }

function messageNode(m, last) {
  const old = drawn.get(m);
  if (old?.last === last) return old.node;
  const node = m.role === "user" ? userMessage(m) : assistantMessage(m, last);
  drawn.set(m, { node, last });
  return node;
}

function drawMessages() {
  const list = $("messages");
  const live = state.chat && state.live.get(state.chat.id);
  const nodes = state.messages.map((m, i) => messageNode(m, m.role !== "user" && i === state.messages.length - 1));
  if (live) nodes.push(live.node);
  nodes.forEach((node, i) => { if (list.childNodes[i] !== node) list.insertBefore(node, list.childNodes[i] || null); });
  while (list.childNodes.length > nodes.length) list.lastChild.remove();
  const empty = !state.messages.length && !live;
  $("welcome").hidden = $("season").hidden = !empty || Boolean(state.project);
  $("project").hidden = !empty || !state.project;
  const inside = state.projects.find((p) => p.id === state.chat?.project_id);
  $("crumb").hidden = empty || !inside;
  if (inside) $("crumb").replaceChildren(icon("folder"), inside.name);
  $("share").hidden = $("chat-menu").hidden = !state.messages.length;
  showHint();
  updateSend();
}

const nearBottom = () => $("scroll").scrollHeight - $("scroll").scrollTop - $("scroll").clientHeight < 90;
const toBottom = () => { $("scroll").scrollTop = $("scroll").scrollHeight; };

// ---- speech ----

const canSpeak = "speechSynthesis" in window;
const SCRIPTS = [
  [/[\u0900-\u097f]/, "hi"], [/[\u0980-\u09ff]/, "bn"], [/[\u0a00-\u0a7f]/, "pa"],
  [/[\u0a80-\u0aff]/, "gu"], [/[\u0b80-\u0bff]/, "ta"], [/[\u0c00-\u0c7f]/, "te"],
  [/[\u0c80-\u0cff]/, "kn"], [/[\u0d00-\u0d7f]/, "ml"], [/[\u0b00-\u0b7f]/, "or"],
  [/[\u0679\u0688\u0691\u06ba\u06be\u06c1\u06d2]/, "ur"], [/[\u0600-\u06ff]/, "ar"],
  [/[\u3040-\u30ff]/, "ja"], [/[\uac00-\ud7af]/, "ko"], [/[\u4e00-\u9fff]/, "zh"],
  [/[\u0400-\u04ff]/, "ru"], [/[\u0e00-\u0e7f]/, "th"], [/[\u0370-\u03ff]/, "el"], [/[\u0590-\u05ff]/, "he"],
];
// Languages in Latin letters are told apart by their most common small words.
const COMMON = {
  en: "the and is of to in you that for with are this it",
  fr: "le les des est et une vous pour dans que qui sur avec je",
  es: "el los las es y una que para con por como del está",
  de: "der die das und ist ein nicht mit für auf sie ich zu",
  pt: "os as é um uma que para com não do da em você",
  it: "il gli è un una che per con non di della sono",
  hi: "hai hain ka ki ke ko mein aap kya nahi aur se ho",
};
const REGION = {
  hi: "IN", bn: "IN", pa: "IN", gu: "IN", ta: "IN", te: "IN", kn: "IN", ml: "IN", or: "IN", ur: "PK", ar: "SA",
  ja: "JP", ko: "KR", zh: "CN", ru: "RU", th: "TH", el: "GR", he: "IL", fr: "FR", es: "ES", de: "DE", pt: "BR", it: "IT",
};

function languageOf(text) {
  const script = SCRIPTS.find(([pattern]) => pattern.test(text))?.[1];
  // Marathi and Hindi share a script, and one of these letters or words tells them apart.
  if (script === "hi" && /\u0933|\u0906\u0939\u0947/.test(text)) return "mr";
  if (script) return script;
  const words = text.toLowerCase().match(/\p{L}+/gu) || [];
  let best = "en";
  let most = 1; // a single match is not enough to switch
  for (const [lang, common] of Object.entries(COMMON)) {
    const set = new Set(common.split(" "));
    const hits = words.filter((w) => set.has(w)).length;
    if (hits > most) [best, most] = [lang, hits];
  }
  return best;
}
const warned = new Set(); // languages already reported as having no voice
const talking = new Set(); // unfinished speech; the browser's own flag can get stuck
let speaker = null; // whoever may speak right now

function silence() {
  speaker = null;
  talking.clear();
  if (canSpeak) speechSynthesis.cancel();
}

/** Turn Markdown into something pleasant to listen to. */
function speakable(text) {
  return text
    .replace(/```[\s\S]*?(```|$)/g, "\nThe code is on your screen.\n")
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/<\/?[a-z!][^>]*>/gi, "")
    .replace(/https?:\/\/\S+/g, "")
    .replace(/^[\s|:-]+$/gm, "")
    .replace(/^\s*([-*+]|#+|>)\s+/gm, "")
    .replace(/^\s*\||\|\s*$/gm, "")
    .replace(/\s*\|\s*/g, ", ")
    .replace(/[*`~]|\b_|_\b/g, "");
}

function pickVoice(language, latin) {
  const voices = speechSynthesis.getVoices();
  const chosen = voices.find((v) => v.voiceURI === localStorage.voice);
  // Hinglish has to be read by an English voice: Hindi ones expect Devanagari.
  if (latin && language === "hi") language = "en";
  if (chosen?.lang.startsWith(language)) return [chosen, chosen.lang];
  const lang = language === "en" ? (/^en/.test(navigator.language) ? navigator.language : "en-IN")
    : `${language}-${REGION[language] || "IN"}`;
  const fits = voices.filter((v) => v.lang.startsWith(lang.slice(0, 2)));
  // Voices on this computer come first: the others send the text to a server.
  return [fits.find((v) => v.localService) || fits[0], lang];
}

function utter(text, context = text) {
  // Judged on the whole reply, as one short sentence says too little.
  const whole = languageOf(speakable(context));
  // Short pieces, because browsers may cut off long ones.
  for (const piece of speakable(text).match(/[^.!?\u0964\u3002\uff01\uff1f\u061f\n]+([.!?]+(?!\s)[^.!?\u0964\u3002\uff01\uff1f\u061f\n]+)*[.!?\u0964\u3002\uff01\uff1f\u061f]*/g) || []) {
    if (!/[\p{L}\p{N}]/u.test(piece)) continue;
    const speech = new SpeechSynthesisUtterance(piece.trim());
    const script = SCRIPTS.some(([pattern]) => pattern.test(piece));
    const [voice, lang] = pickVoice(script ? languageOf(piece) : whole, !script);
    if (voice) speech.voice = voice;
    else if (speechSynthesis.getVoices().length && !warned.has(lang)) {
      warned.add(lang);
      const name = new Intl.DisplayNames(["en"], { type: "language" }).of(lang.slice(0, 2));
      toast(`This browser has no ${name} voice. Microsoft Edge has more voices.`);
    }
    speech.lang = lang;
    talking.add(speech);
    for (const type of ["end", "error"]) speech.addEventListener(type, () => talking.delete(speech));
    speechSynthesis.speak(speech);
  }
}

/** Speaks a growing text, one finished sentence at a time. */
function startSpeaker() {
  silence();
  let spoken = 0;
  const me = {
    push(text, finished = false) {
      if (speaker !== me) return;
      let end = finished ? text.length : 0;
      if (!finished) {
        const fresh = text.slice(spoken);
        for (const mark of fresh.matchAll(/(?<!\d)[.!?\u0964\u061f]+["')*_]*\s|[\u3002\uff01\uff1f\u0964]|\n/g)) {
          const at = mark.index + mark[0].length;
          // Never stop inside a code block, or its rest would be read out.
          if (fresh.slice(0, at).split("```").length % 2) end = spoken + at;
        }
      }
      if (end > spoken) utter(text.slice(spoken, end), text.slice(0, end));
      spoken = Math.max(spoken, end);
    },
  };
  speaker = me;
  return me;
}

function speak(text) {
  if (talking.size) return silence();
  startSpeaker().push(text, true);
}

function setupVoice() {
  if (!canSpeak) return;
  speechSynthesis.getVoices(); // starts loading them
  const button = $("voice");
  button.hidden = false;
  const show = () => button.setAttribute("aria-pressed", String(localStorage.speak === "on"));
  show();
  button.addEventListener("click", () => {
    localStorage.speak = localStorage.speak === "on" ? "off" : "on";
    if (localStorage.speak === "off") silence();
    show();
    toast(localStorage.speak === "on" ? "Anu will speak its replies" : "Anu will reply silently");
  });
  addEventListener("pagehide", silence);
}

// ---- replies ----

const calm = matchMedia("(prefers-reduced-motion: reduce)");

/** How a reply came about: the model's own thoughts and the tools it used, behind an arrow. */
function thinkingBox(trail = [], open = false, ontoggle) {
  const mark = el("span", { class: "dot" });
  const label = el("span", { class: "label" });
  const list = el("div", { class: "trail" });
  const node = el("details", { class: "thinking", open, ontoggle }, el("summary", {}, mark, label, icon("chevron")), list);
  const box = { node, list, thoughts: false };
  box.title = (text, busy) => { label.textContent = text; mark.hidden = !busy; };
  box.took = (seconds) => {
    const s = Math.round(seconds);
    const time = s < 60 ? `${s} second${s === 1 ? "" : "s"}` : `${Math.floor(s / 60)} min ${s % 60} s`;
    box.title(s < 1 ? "How Anu got here" : `${box.thoughts ? "Thought" : "Worked"} for ${time}`, false);
  };
  box.thought = () => {
    box.thoughts = true;
    const part = el("div", { class: "md" });
    list.append(part);
    return part;
  };
  box.step = ({ step, detail }, done = true) => {
    const row = el("div", { class: "step" }, done ? icon("check") : el("span", { class: "spin" }),
      el("span", {}, step, detail ? el("small", {}, detail) : null));
    list.append(row);
    return row;
  };
  for (const item of trail) {
    if (item.step) box.step(item);
    else renderMarkdown(box.thought(), item.thought);
  }
  return box;
}

/** Puts the moving dot right after the last word. */
function placeDot(body) {
  let at = body;
  while (/^(P|UL|OL|LI|H\d|PRE|BLOCKQUOTE|TABLE|TBODY|THEAD|TR|TD|TH)$/.test(at.lastElementChild?.tagName)) {
    const last = at.lastChild;
    if (last.nodeType === Node.TEXT_NODE && last.data.trim()) break;
    at = at.lastElementChild;
  }
  if (at.tagName === "PRE") at = at.lastElementChild || at;
  const dot = el("span", { class: "dot", "aria-hidden": "true" });
  // The dot is new on every repaint, so the pulse takes its place from the clock.
  dot.style.animationDelay = `${-(performance.now() % 1200)}ms`;
  at.append(dot);
}

function liveReply() {
  const box = thinkingBox();
  const body = el("div", { class: "md" });
  const cards = el("div");
  const live = { node: el("article", { class: "msg", "aria-busy": "true" }, box.node, body, cards), text: "", error: "", box };
  const rows = new Map();
  const began = performance.now();
  let frame = 0;
  let rest = 0;
  let shown = 0;
  const writeBody = growing(body);
  let writeThought = null;
  let thoughtText = "";
  let thoughtNew = false;
  box.title("Thinking", true);
  box.node.addEventListener("toggle", () => next());

  // Text arrives in lumps. It is written out evenly, and never falls far behind.
  const paint = () => {
    frame = 0;
    const start = performance.now();
    if (start < rest) return next();
    const follow = nearBottom();
    if (thoughtNew && box.node.open) { // nobody sees it while the arrow is closed
      thoughtNew = false;
      const inner = box.list.scrollHeight - box.list.scrollTop - box.list.clientHeight < 40;
      writeThought(thoughtText);
      if (inner) box.list.scrollTop = box.list.scrollHeight;
    }
    const behind = live.text.length - shown;
    if (behind > 0) {
      shown += calm.matches ? behind : Math.max(Math.min(2, behind), Math.ceil(behind / 10));
      if (/[\udc00-\udfff]/.test(live.text[shown] || "")) shown++; // never half an emoji
      const part = writeBody(live.text.slice(0, shown));
      if (live.text.trim()) placeDot(part);
    }
    if (follow && live.node.isConnected) toBottom();
    rest = performance.now() + 2 * (performance.now() - start); // long replies repaint less often
    if (shown < live.text.length) next();
  };
  const next = () => { frame ||= requestAnimationFrame(paint); };

  live.handle = (event) => {
    if (event.type === "token") {
      const first = !live.text.trim();
      live.text += event.text;
      if (live.text.trim() && (first || live.waiting)) {
        live.waiting = false;
        box.took((performance.now() - began) / 1000);
        box.node.hidden = !box.list.childElementCount;
      }
      next();
    } else if (event.type === "status") {
      live.waiting = true;
      box.node.hidden = false;
      box.title("Thinking", true);
    } else if (event.type === "thought") {
      if (event.new || !writeThought) {
        if (thoughtNew) writeThought(thoughtText);
        [writeThought, thoughtText] = [growing(box.thought()), ""];
      }
      thoughtText += event.text;
      thoughtNew = true;
      next();
    } else if (event.type === "step") {
      const item = { step: event.label, detail: event.detail };
      const old = rows.get(event.id);
      const row = box.step(item, event.done);
      old?.replaceWith(row);
      rows.set(event.id, row);
      if (!event.done) box.title(event.detail ? `${event.label}: ${event.detail}` : event.label, true);
    } else if (event.type === "card") {
      const drawn = drawCard(event.card);
      if (drawn) cards.append(drawn);
    } else if (event.type === "notice") {
      toast(event.text);
    } else if (event.type === "error") {
      live.error = event.text;
    } else if (event.type === "done") {
      live.id = event.message?.id;
    }
  };
  /** Lets the last words finish writing, but never holds the reply up for long. */
  live.settle = async () => {
    const until = performance.now() + 1200;
    while (shown < live.text.length && !document.hidden && live.node.isConnected && performance.now() < until) {
      await new Promise((done) => setTimeout(done, 30));
    }
  };
  live.end = () => cancelAnimationFrame(frame);
  return live;
}

async function reply(body) {
  const chat = state.chat;
  const live = liveReply();
  askToNotify(); // sending is the key press that lets the browser ask
  const voice = canSpeak && localStorage.speak === "on" ? startSpeaker() : silence();
  state.live.set(chat.id, live);
  drawMessages();
  toBottom();
  try {
    const response = await request("POST", `chats/${chat.id}/run`, { ...body, model: $("model").value || null });
    // Stop was pressed before the server knew about this reply, so ask again.
    if (live.stopping) api("POST", `chats/${chat.id}/stop`).catch(() => {});
    for await (const event of readEvents(response)) {
      live.handle(event);
      if (event.type === "token") voice?.push(live.text);
    }
  } catch (error) {
    live.error = error.status ? error.message : "The connection was lost.";
    if (!error.status) await waitUntilIdle(chat.id);
  }
  voice?.push(live.text, true);
  if (!live.error) await live.settle();
  live.end();
  notifyReply(live, chat.id, openChat);
  // Facts are saved just after a reply, so look shortly afterwards.
  if (state.me.auto_memory && !live.error) for (const wait of [4000, 15000]) setTimeout(announceMemory, wait);
  if (live.id && live.box.node.open) state.opened.add(live.id); // stays open if it was
  state.live.delete(chat.id);
  if (state.chat?.id === chat.id) {
    await loadMessages(chat.id, live.error).catch(() => drawMessages());
  }
  loadChats();
  setTimeout(loadChats, 4000); // picks up the generated title
}

async function* readEvents(response) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return;
    buffer += value;
    const parts = buffer.split("\n\n");
    buffer = parts.pop();
    for (const part of parts) if (part.startsWith("data: ")) yield JSON.parse(part.slice(6));
  }
}

async function waitUntilIdle(id) {
  for (let i = 0; i < 100; i++) {
    await new Promise((done) => setTimeout(done, 2000));
    try {
      if (!(await api("GET", `chats/${id}`)).busy) return;
    } catch (error) {
      if (error.status) return;
    }
  }
}

async function loadMessages(id, error = "") {
  const view = state.view;
  const chat = await api("GET", `chats/${id}`);
  if (view !== state.view) return null;
  const follow = nearBottom();
  const before = new Map(state.messages.filter((m) => m.id).map((m) => [m.id, m]));
  chat.messages = chat.messages.map((m) => {
    const old = before.get(m.id);
    return old && JSON.stringify(old) === JSON.stringify(m) ? old : m;
  });
  state.chat = chat;
  const kept = error && chat.messages.at(-1)?.error !== error;
  state.messages = kept ? [...chat.messages, { role: "assistant", error }] : chat.messages;
  document.title = `${chat.title} - Anu`;
  drawMessages();
  if (follow) toBottom();
  return chat;
}

async function openChat(id, push = true) {
  silence();
  closePanel();
  state.view++;
  state.project = null;
  if (push) history.pushState({}, "", `/c/${id}`);
  closeDrawer();
  clearUploads();
  try {
    const chat = await loadMessages(id);
    if (!chat) return;
    toBottom();
    drawChats();
    // A reply started earlier, or in another tab, is still being written.
    if (chat.busy && !state.live.has(id)) {
      const live = liveReply();
      state.live.set(id, live);
      drawMessages();
      toBottom();
      await waitUntilIdle(id);
      state.live.delete(id);
      notifyReply(live, id, openChat);
      if (state.chat?.id === id) await loadMessages(id);
    }
  } catch (error) {
    toast(error.message);
    if (error.status === 404) newChat();
  }
}

function newChat(push = true) {
  silence();
  closePanel();
  state.view++;
  state.chat = null;
  state.project = null;
  state.messages = [];
  if (push) history.pushState({}, "", "/");
  document.title = "Anu.ai";
  closeDrawer();
  clearUploads();
  drawMessages();
  drawChats();
  $("input").focus();
}

async function ensureChat() {
  if (state.chat) return state.chat;
  const view = state.view;
  state.creating ||= api("POST", "chats", { project_id: state.project?.id || null }).finally(() => { state.creating = null; });
  const chat = await state.creating;
  if (view === state.view && !state.chat) {
    state.chat = chat;
    history.replaceState({}, "", `/c/${chat.id}`);
  }
  return chat;
}

const submit = guard(async () => {
  let text = $("input").value.trim();
  const files = state.uploads.filter((u) => u.id);
  if (streaming() || state.sending || (!text && !files.length) || state.uploads.length !== files.length) return;
  state.sending = true;
  try {
    await ensureChat();
  } finally {
    state.sending = false;
  }
  if (state.quote && text) text = `${state.quote.replace(/^/gm, "> ")}\n\n${text}`;
  setQuote("");
  $("input").value = "";
  state.uploads = [];
  drawUploads();
  resizeInput();
  const { make } = state;
  setMake("");
  state.messages.push({ role: "user", content: text, files });
  await reply({ text, files: files.map((f) => f.id), make });
});

// What the next message makes: its icon, name and what to write in the box.
const CREATE = {
  image: ["image", "Picture", "Describe the image you want"],
  instagram: ["spark", "Instagram post", "What is the post about? You can attach your photo"],
  slides: ["slides", "Presentation", "What is it about, who is it for, and how many slides?"],
  whatsapp: ["tone", "WhatsApp message", "Who is it for, and what should it say?"],
  email: ["mail", "Email", "Who is it for, and what should it say?"],
  ideas: ["idea", "Fresh ideas", "What do you need ideas for?"],
  theme: ["palette", "Theme for Anu", "Describe the look, such as: a quiet night sky over the hills"],
};
const MAKERS = {
  quiz: ["quiz", "Quiz", "What should the quiz be about? You can attach notes"],
  flashcards: ["cards", "Flashcards", "What do you want to learn? You can attach notes"],
  flowchart: ["flow", "Flowchart", "Which process should Anu draw?"],
  match: ["game", "Matching game", "Topic for a matching game"],
  guess: ["letters", "Guess the word", "Topic for a word game"],
};

function setMake(make, hint) {
  state.make = make;
  for (const [id, sign, name, makers] of [["create", "spark", "Create", CREATE], ["learn", "learn", "Learn", MAKERS]]) {
    const maker = makers[make];
    $(id).setAttribute("aria-pressed", String(Boolean(maker)));
    $(id).replaceChildren(icon(maker ? maker[0] : sign), el("span", {}, maker ? maker[1] : name));
  }
  $("input").placeholder = hint || (CREATE[make] || MAKERS[make])?.[2] || "Message Anu";
  if (!make) showHint();
}

// The follow-up the last reply expects, shown in the empty box. Tab takes it.
function showHint() {
  state.hint = "";
  if (state.make) return;
  const last = state.messages.at(-1);
  const busy = state.chat && state.live.has(state.chat.id);
  // Only where there is likely a keyboard with a Tab key.
  if (!busy && last?.role === "assistant" && matchMedia("(any-pointer: fine)").matches) state.hint = last.next || "";
  $("input").placeholder = state.hint ? `${state.hint}   (press Tab)` : "Message Anu";
}

// How Anu talks. The keys are the same as in anu/agent/styles.py.
const STYLES = {
  "": ["Normal", "Clear and warm"],
  professional: ["Professional", "Polished and businesslike"],
  friendly: ["Friendly", "Relaxed, like a good friend"],
  honest: ["Blunt and honest", "The real opinion, not softened"],
  rude: ["Rude and funny", "Roasts you, but still helps"],
  short: ["Short", "Just the answer"],
  teacher: ["Patient teacher", "Step by step, with examples"],
};

function drawStyle() {
  const style = state.me?.style || "";
  $("style").setAttribute("aria-pressed", String(Boolean(style)));
  $("style").replaceChildren(icon("tone"), el("span", {}, style ? STYLES[style][0] : "Style"));
}

const setStyle = guard(async (style) => {
  await api("PATCH", "me", { style });
  state.me.style = style;
  drawStyle();
  toast(style ? `Anu's style is now: ${STYLES[style][0]}` : "Anu talks normally again");
});

function updateSend() {
  const button = $("send");
  const busy = Boolean(streaming());
  button.replaceChildren(icon(busy ? "stop" : "up"));
  button.setAttribute("aria-label", busy ? "Stop" : "Send");
  const waiting = state.uploads.some((u) => !u.id);
  button.disabled = !busy && (waiting || (!$("input").value.trim() && !state.uploads.length));
}

function resizeInput() {
  const box = $("input");
  box.style.height = "auto";
  box.style.height = `${Math.min(box.scrollHeight, 220)}px`;
  updateSend();
}

// ---- attachments ----

const addFiles = guard(async (list) => {
  const files = [...list].slice(0, 10 - state.uploads.length);
  if (!files.length) return;
  const view = state.view;
  const waiting = files.map((f) => ({ name: f.name, file: f }));
  state.uploads.push(...waiting);
  drawUploads();
  const chat = await ensureChat().catch((error) => {
    state.uploads = state.uploads.filter((u) => !waiting.includes(u));
    drawUploads();
    throw error;
  });
  await Promise.all(waiting.map(async (upload) => {
    const form = new FormData();
    form.append("file", upload.file);
    form.append("chat_id", chat.id);
    try {
      if (upload.file.size > state.me.max_upload_mb * 1024 ** 2) {
        throw new Error(`${upload.name} is larger than ${state.me.max_upload_mb} MB.`);
      }
      Object.assign(upload, await api("POST", "files", form));
    } catch (error) {
      state.uploads = state.uploads.filter((u) => u !== upload);
      toast(error.message);
    }
    if (view === state.view) drawUploads();
  }));
});

function drawUploads() {
  $("attachments").replaceChildren(...state.uploads.map((u) => fileChip(u, () => {
    state.uploads = state.uploads.filter((x) => x !== u);
    if (u.id) api("DELETE", `files/${u.id}`).catch(() => {});
    drawUploads();
  })));
  updateSend();
}

function setQuote(text) {
  state.quote = text.length > 1500 ? `${text.slice(0, 1500)}…` : text;
  $("quote").hidden = !state.quote;
  $("quote").replaceChildren(...state.quote
    ? [el("span", { dir: "auto" }, state.quote), iconButton("close", "Remove the quote", () => setQuote(""))]
    : []);
}

/** Shows a Reply button over text selected in one of Anu's replies. */
function setupQuoting() {
  const button = $("ask-about");
  let picked = "";
  button.append(icon("reply"), "Reply");
  const update = () => {
    const selection = getSelection();
    const holder = (node) => (node?.nodeType === Node.TEXT_NODE ? node.parentElement : node)?.closest("#messages .msg:not(.user) > .md");
    picked = selection.isCollapsed ? "" : selection.toString().trim();
    button.hidden = !picked || !holder(selection.anchorNode) || !holder(selection.focusNode);
    if (button.hidden) return;
    const at = selection.getRangeAt(0).getBoundingClientRect();
    button.style.left = `${Math.max(8, Math.min(at.left + at.width / 2 - button.offsetWidth / 2, innerWidth - button.offsetWidth - 8))}px`;
    // Above the selection, or below it at the top of the screen. Phones put their own menu above.
    const above = at.top - button.offsetHeight - 8;
    button.style.top = `${above < 56 || matchMedia("(hover: none)").matches ? Math.min(at.bottom + 8, innerHeight - 48) : above}px`;
  };
  // Waits until the selecting is over, so the button does not jump about.
  let timer;
  document.addEventListener("selectionchange", () => {
    clearTimeout(timer);
    timer = setTimeout(update, 250);
  });
  $("scroll").addEventListener("scroll", () => { button.hidden = true; });
  button.addEventListener("pointerdown", (event) => event.preventDefault()); // keeps the selection
  button.addEventListener("click", () => {
    setQuote(picked);
    getSelection().removeAllRanges();
    button.hidden = true;
    $("input").focus();
  });
}

function clearUploads() {
  setQuote("");
  state.uploads = [];
  drawUploads();
}

// ---- sidebar ----

const loadChats = guard(async (more = false) => {
  const params = new URLSearchParams({ q: $("search").value });
  if (more === true && state.next) params.set("before", state.next);
  const search = params.get("q");
  const page = await api("GET", `chats?${params}`);
  if (search !== $("search").value) return; // a newer search is on its way
  state.chats = more === true ? [...state.chats, ...page.chats] : page.chats;
  state.next = page.next;
  drawChats();
});

function drawChats() {
  const today = new Date().setHours(0, 0, 0, 0) / 1000;
  const group = (c) => c.pinned ? "Pinned" : c.updated_at >= today ? "Today"
    : c.updated_at >= today - 86400 ? "Yesterday" : c.updated_at >= today - 7 * 86400 ? "Last 7 days" : "Older";
  const nodes = [];
  let heading;
  for (const chat of state.chats) {
    if (group(chat) !== heading) nodes.push(el("h2", {}, heading = group(chat)));
    const place = $("search").value && state.projects.find((p) => p.id === chat.project_id);
    const open = (event) => {
      if (event.ctrlKey || event.metaKey || event.shiftKey) return;
      event.preventDefault();
      openChat(chat.id);
    };
    nodes.push(el("div", { class: `chat ${chat.id === state.chat?.id ? "current" : ""}` },
      el("a", { href: `/c/${chat.id}`, title: chat.title, onclick: open }, place ? `${place.name}: ${chat.title}` : chat.title),
      iconButton("dots", `Options for ${chat.title}`, (event) => chatMenu(event.currentTarget, chat))));
  }
  if (!nodes.length) nodes.push(el("p", {}, $("search").value ? "No chats match." : "Your chats will appear here."));
  if (state.next) nodes.push(el("button", { class: "link", onclick: () => loadChats(true) }, "Show older chats"));
  $("chats").replaceChildren(...nodes);
  drawProjects();
}

function chatMenu(anchor, chat) {
  const patch = (body) => guard(async () => {
    await api("PATCH", `chats/${chat.id}`, body);
    if (body.archived && chat.id === state.chat?.id) newChat();
    else if (chat.id === state.chat?.id) await loadMessages(chat.id);
    loadChats();
    if (state.project) openProject(state.project.id, false);
  });
  openMenu(anchor, [
    ["pen", "Rename", () => ask("Rename chat", chat.title, (title) => patch({ title })())],
    ["pin", chat.pinned ? "Unpin" : "Pin", patch({ pinned: !chat.pinned })],
    ["folder", "Move to project", () => moveDialog(chat, patch)],
    ["share", "Share", () => shareDialog(chat)],
    ["save", "Download", () => { location.href = `/api/chats/${chat.id}/export`; }],
    ["box", "Archive", patch({ archived: true })],
    ["trash", "Delete", () => confirmDialog("Delete this chat?", `"${chat.title}" and its files will be gone for good.`, "Delete", async () => {
      await api("DELETE", `chats/${chat.id}`);
      if (chat.id === state.chat?.id) newChat();
      loadChats();
      if (state.project) openProject(state.project.id, false);
    }), "danger"],
  ]);
}

function openMenu(anchor, items) {
  const menu = $("menu");
  menu.replaceChildren(...items.map(([name, label, run, cls = ""]) =>
    el("button", { type: "button", role: "menuitem", class: cls, onclick: () => { menu.hidden = true; run(); } }, icon(name), label)));
  menu.hidden = false;
  const at = anchor.getBoundingClientRect();
  menu.style.left = `${Math.max(8, Math.min(at.left, innerWidth - menu.offsetWidth - 8))}px`;
  // Below the button, or above it when there is no room.
  const fits = at.bottom + menu.offsetHeight + 12 < innerHeight;
  menu.style.top = `${Math.max(8, fits ? at.bottom + 4 : at.top - menu.offsetHeight - 8)}px`;
  menu.firstChild.focus();
  menu.onkeydown = (event) => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (event.key === "Escape") { menu.hidden = true; (anchor === $("composer") ? $("input") : anchor).focus(); }
    if (!step) return;
    event.preventDefault();
    const all = [...menu.children];
    all.at((all.indexOf(document.activeElement) + step) % all.length).focus();
  };
}

// ---- projects ----

const loadProjects = guard(async () => {
  state.projects = await api("GET", "projects");
  drawProjects();
});

function drawProjects() {
  $("projects").replaceChildren(
    ...(state.projects.length ? [el("h2", {}, "Projects")] : []),
    ...state.projects.map((p) => el("div", { class: `chat ${state.project?.id === p.id ? "current" : ""}` },
      el("a", { class: "folder", href: `/p/${p.id}`, title: p.name, onclick: (event) => {
        if (event.ctrlKey || event.metaKey || event.shiftKey) return;
        event.preventDefault();
        openProject(p.id);
      } }, icon("folder"), p.name))),
    el("button", { class: "add", onclick: () => projectDialog() }, icon("plus"), "New project"));
}

function projectDialog(project) {
  const name = el("input", { required: true, maxlength: "80", placeholder: "For example: Final-year thesis" });
  const instructions = el("textarea", { maxlength: "5000", placeholder: "Optional. What Anu should know or do in every chat here." });
  name.value = project?.name || "";
  instructions.value = project?.instructions || "";
  openDialog(project ? "Edit project" : "New project", el("form", { class: "list", onsubmit: guard(async (event) => {
    event.preventDefault();
    if (!name.value.trim()) return;
    const body = { name: name.value, instructions: instructions.value };
    const saved = await api(project ? "PUT" : "POST", project ? `projects/${project.id}` : "projects", body);
    closeDialog();
    await openProject(saved.id, !project);
  }) }, el("label", {}, "Name", name), el("label", {}, "Instructions", instructions),
  el("div", { class: "row" }, el("button", { class: "primary" }, project ? "Save" : "Create project"))));
  name.focus();
}

const openProject = guard(async (id, push = true) => {
  silence();
  const view = ++state.view;
  let project, page;
  try {
    [project, page] = await Promise.all([api("GET", `projects/${id}`), api("GET", `chats?limit=100&project=${id}`)]);
  } catch (error) {
    if (error.status === 404) newChat();
    throw error;
  }
  if (view !== state.view) return;
  state.chat = null;
  state.messages = [];
  state.project = project;
  if (push) history.pushState({}, "", `/p/${id}`);
  document.title = `${project.name} - Anu`;
  closeDrawer();
  clearUploads();
  const picker = el("input", { type: "file", hidden: true, multiple: true, accept: $("file").accept });
  picker.addEventListener("change", guard(async () => {
    toast("Adding files");
    const results = await Promise.allSettled([...picker.files].map((file) => {
      const form = new FormData();
      form.append("file", file);
      form.append("project_id", id);
      return api("POST", "files", form);
    }));
    const failed = results.find((r) => r.status === "rejected");
    if (state.project?.id === id) await openProject(id, false);
    toast(failed ? failed.reason.message : "Files added");
  }));
  const again = (fn) => guard(async () => { await fn(); await openProject(id, false); });
  $("project").replaceChildren(
    el("header", {}, el("h1", {}, project.name), el("div", { class: "row" },
      iconButton("pen", "Edit project", () => projectDialog(project)),
      iconButton("trash", "Delete project", () => confirmDialog("Delete this project?", "Its files and instructions will be gone for good. Its chats move to your normal chat list.", "Delete", async () => {
        await api("DELETE", `projects/${id}`);
        newChat();
        loadChats();
        loadProjects();
      })))),
    project.instructions ? el("section", {}, el("h2", {}, "Instructions"), el("p", { class: "quote" }, project.instructions)) : "",
    el("section", {}, el("div", { class: "head" }, el("h2", {}, "Files"), picker,
      el("button", { class: "secondary", onclick: () => picker.click() }, "Add files")),
    project.files.length ? el("div", { class: "list" }, project.files.map((f) => el("div", {}, icon("file"), el("span", {}, f.name),
      iconButton("trash", `Delete ${f.name}`, again(() => api("DELETE", `files/${f.id}`))))))
      : el("p", { class: "muted" }, "Anu can read documents you add here in every chat of this project.")),
    el("section", {}, el("h2", {}, "Chats"), page.chats.length
      ? el("div", {}, page.chats.map((c) => el("button", { class: "open", onclick: () => openChat(c.id) }, el("span", {}, c.title), el("span", { class: "muted" }, when(c.updated_at)))))
      : el("p", { class: "muted" }, "Write a message below to start the first chat in this project.")));
  drawMessages();
  drawChats();
  await loadProjects();
});

function moveDialog(chat, patch) {
  const go = (project_id) => () => { closeDialog(); patch({ project_id })(); };
  const others = state.projects.filter((p) => p.id !== chat.project_id);
  openDialog("Move to project", el("div", {},
    others.map((p) => el("button", { class: "side-action", onclick: go(p.id) }, icon("folder"), p.name)),
    chat.project_id ? el("button", { class: "side-action", onclick: go("") }, icon("close"), "Take out of the project") : null,
    others.length || chat.project_id ? null : el("p", { class: "muted" }, "Create a project in the sidebar first.")));
}

// ---- library ----

const fileSize = (n) => n > 1024 ** 2 ? `${(n / 1024 ** 2).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`;

const openLibrary = guard(async (tab = "") => {
  const search = el("input", { type: "search", placeholder: "Search files", "aria-label": "Search files" });
  const body = el("div", { class: "list" });
  const tabs = [["", "All files"], ["image", "Images"], ["document", "Documents"], ["prompts", "Prompts"]];
  const use = (file) => guard(async () => {
    closeDialog();
    if (state.uploads.length >= 10) throw new Error("A message can have at most 10 files.");
    const chat = await ensureChat();
    state.uploads.push(await api("POST", `files/${file.id}/copy`, { chat_id: chat.id }));
    drawUploads();
    $("input").focus();
  });
  const show = guard(async () => {
    const current = tab;
    if (tab === "prompts") {
      body.classList.remove("gallery");
      const prompts = await api("GET", "prompts");
      const text = el("textarea", { required: true, maxlength: "8000", placeholder: "For example: Summarise this in three points and list the open questions.", "aria-label": "New prompt" });
      body.replaceChildren(...prompts.map((p) => el("div", {}, el("span", {}, p.title),
        el("button", { class: "secondary", onclick: () => { closeDialog(); insertPrompt(p); } }, "Use"),
        iconButton("trash", `Delete ${p.title}`, guard(async () => { await api("DELETE", `prompts/${p.id}`); show(); })))),
      el("form", { class: "list", onsubmit: guard(async (event) => {
        event.preventDefault();
        await api("POST", "prompts", { text: text.value });
        show();
      }) }, el("p", { class: "muted" }, "Type / in an empty message box to use a saved prompt."), text,
      el("div", { class: "row" }, el("button", { class: "primary" }, "Save prompt"))));
      return;
    }
    const query = search.value;
    const data = await api("GET", `library?${new URLSearchParams({ q: query, kind: tab })}`);
    if (current !== tab || query !== search.value) return;
    body.classList.toggle("gallery", tab === "image");
    body.replaceChildren(...data.files.map((f) => el("div", {},
      f.kind === "image" ? el("img", { src: `/api/files/${f.id}`, alt: "", loading: "lazy" }) : icon("file"),
      el("span", {}, el("a", { class: "link", href: `/api/files/${f.id}`, target: "_blank" }, f.name),
        el("small", {}, `${f.place}, ${fileSize(f.size)}, ${when(f.created_at)}`)),
      el("button", { class: "secondary", onclick: use(f) }, "Use"),
      iconButton("trash", `Delete ${f.name}`, guard(async () => { await api("DELETE", `files/${f.id}`); show(); })))),
    el("p", { class: "muted" }, data.files.length ? `${fileSize(data.used)} of ${fileSize(data.limit)} used`
      : query ? "No files match." : "Files you add to chats and projects appear here."));
  });
  const bar = el("div", { class: "tabs" }, tabs.map(([key, label]) => el("button", {
    type: "button", "aria-pressed": String(key === tab), onclick: (event) => {
      tab = key;
      for (const b of bar.children) b.setAttribute("aria-pressed", String(b === event.currentTarget));
      search.hidden = key === "prompts";
      show();
    } }, label)));
  let timer;
  search.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(show, 250); });
  openDialog("Library", bar, search, body);
  await show();
});

function insertPrompt(prompt) {
  $("input").value = prompt.text;
  resizeInput();
  $("input").focus();
}

const promptMenu = guard(async () => {
  const prompts = await api("GET", "prompts");
  if ($("input").value !== "/") return;
  if (!prompts.length) return toast("No saved prompts yet. Add some in the Library.");
  openMenu($("composer"), prompts.slice(0, 8).map((p) => ["file", p.title, () => insertPrompt(p)]));
});

function closeDrawer() {
  if (innerWidth <= 760) toggleSidebar(false);
}
function toggleSidebar(open) {
  $("app").classList.toggle("closed", !open);
  $("scrim").hidden = !open;
}

// ---- dialogs ----

function openDialog(title, ...content) {
  const dialog = $("dialog");
  dialog.replaceChildren(el("div", { class: "dlg" },
    el("header", {}, el("h2", {}, title), iconButton("close", "Close", () => dialog.close())), ...content));
  dialog.setAttribute("aria-label", title);
  dialog.classList.remove("wide");
  if (!dialog.open) dialog.showModal();
}
const closeDialog = () => $("dialog").close();

function ask(title, value, done) {
  const input = el("input", { "aria-label": title, maxlength: "120", required: true });
  input.value = value;
  openDialog(title, el("form", { onsubmit: (event) => {
    event.preventDefault();
    if (!input.value.trim()) return;
    closeDialog();
    done(input.value.trim());
  } }, el("div", { class: "inline" }, input, el("button", { class: "primary" }, "Save"))));
  input.select();
}

function confirmDialog(title, text, action, run) {
  openDialog(title, el("p", {}, text), el("div", { class: "row" },
    el("button", { class: "secondary", onclick: closeDialog }, "Cancel"),
    el("button", { class: "secondary danger", onclick: guard(async () => { await run(); closeDialog(); }) }, action)));
}

const shareDialog = guard(async (chat) => {
  const { share_id: id } = await api("POST", `chats/${chat.id}/share`);
  const url = `${location.origin}/share/${id}`;
  openDialog("Share chat",
    el("p", {}, "Anyone with this link can read the chat up to now. Later messages and attached files stay private."),
    el("div", { class: "inline" },
      el("input", { value: url, readonly: "", "aria-label": "Link" }),
      el("button", { class: "primary", onclick: () => copy(url) }, "Copy link")),
    el("div", { class: "row" }, el("button", { class: "secondary danger", onclick: guard(async () => {
      await api("DELETE", `chats/${chat.id}/share`);
      closeDialog();
      toast("The link no longer works");
    }) }, "Stop sharing")));
});

const openSettings = guard(async (tab) => {
  if (typeof tab === "string") state.settingsTab = tab;
  const [memories, files, archived, protection] = await Promise.all([
    api("GET", "memories"), api("GET", "files"), api("GET", "chats?archived=true&limit=100"), api("GET", "me/security")]);
  const again = (fn) => guard(async (...args) => { await fn(...args); await openSettings(); });
  const field = (label, name, node) => { node.name = name; return el("label", {}, label, node); };
  const input = (value = "", type = "text") => { const n = el("input", { type }); n.value = value; return n; };

  const theme = el("select", {}, ["system", "light", "dark"].map((t) => el("option", { value: t }, t[0].toUpperCase() + t.slice(1))));
  theme.value = localStorage.theme || "system";
  theme.addEventListener("change", () => { localStorage.theme = theme.value; if (localStorage.season === "mine") localStorage.season = season.value = "auto"; showLook(); });
  const looks = { ...SEASONS, auto: `Automatic (${seasonNow()} now)`, ...(ownLook() ? { mine: `My look: ${ownLook().title}` } : {}) };
  const season = el("select", {}, Object.entries(looks).map(([value, name]) => el("option", { value }, name)));
  season.value = localStorage.season in looks ? localStorage.season : "auto";
  season.addEventListener("change", () => { localStorage.season = season.value; showLook(); });
  const voices = canSpeak ? speechSynthesis.getVoices() : [];
  const voice = el("select", {}, el("option", { value: "" }, "Automatic"), voices.map((v) =>
    el("option", { value: v.voiceURI }, `${v.name}${v.localService ? "" : " (online)"}`)));
  voice.value = voices.some((v) => v.voiceURI === localStorage.voice) ? localStorage.voice : "";
  voice.addEventListener("change", () => {
    localStorage.voice = voice.value;
    silence();
    utter("Hello, this is how I sound.");
  });
  const dictation = el("select", {}, el("option", { value: "" }, "Same as the browser"), DICTATION.map((code) => {
    const name = new Intl.DisplayNames(["en"], { type: "language" }).of(code.split("-")[0]);
    const own = new Intl.DisplayNames([code], { type: "language" }).of(code.split("-")[0]);
    return el("option", { value: code }, name === own ? name : `${name} (${own})`);
  }));
  dictation.value = localStorage.dictation || "";
  dictation.addEventListener("change", () => { localStorage.dictation = dictation.value; });
  const instructions = el("textarea", { maxlength: "3000", placeholder: "For example: keep answers short. I am learning Python." });
  instructions.value = state.me.instructions;
  const style = el("select", {}, Object.entries(STYLES).map(([key, [label, about]]) => el("option", { value: key }, `${label}: ${about.toLowerCase()}`)));
  style.value = state.me.style;

  const profile = el("form", { class: "list", onsubmit: guard(async (event) => {
    event.preventDefault();
    await api("PATCH", "me", Object.fromEntries(new FormData(event.target)));
    await loadMe();
    toast("Saved");
  }) }, field("Name", "name", input(state.me.name)), field("Style", "style", style), field("What else should Anu know or do?", "instructions", instructions),
  el("div", { class: "row" }, el("button", { class: "primary" }, "Save")));

  const auto = el("input", { type: "checkbox" });
  auto.checked = state.me.auto_memory;
  auto.addEventListener("change", guard(async () => {
    await api("PATCH", "me", { auto_memory: auto.checked });
    await loadMe();
  }));

  const newMemory = el("input", { placeholder: "Add a fact about you", "aria-label": "New memory", maxlength: "400" });
  const memory = el("section", {}, el("h3", {}, "Memory"),
    el("p", { class: "muted" }, "Facts Anu uses in every chat."),
    el("label", { class: "check" }, auto, "Save facts about me by itself, from what I type"),
    el("div", { class: "list" }, memories.map((m) => el("div", {}, el("span", {}, m.text),
      m.active ? null : el("button", { class: "secondary", title: "Suggested in a chat that read outside content", onclick: again(() => api("POST", `memories/${m.id}/keep`)) }, "Keep"),
      iconButton("trash", `Forget ${m.text}`, again(() => api("DELETE", `memories/${m.id}`)))))),
    el("form", { class: "inline", onsubmit: again(async (event) => {
      event.preventDefault();
      await api("POST", "memories", { text: newMemory.value });
    }) }, newMemory, el("button", { class: "secondary" }, "Add")));

  const picker = el("input", { type: "file", hidden: true, accept: ".pdf,.docx,.xlsx,.pptx,.txt,.md,.csv,.json" });
  picker.addEventListener("change", again(async () => {
    const form = new FormData();
    form.append("file", picker.files[0]);
    await api("POST", "files", form);
  }));
  const knowledge = el("section", {}, el("h3", {}, "Knowledge base"),
    el("p", { class: "muted" }, "Documents Anu can read in every chat."),
    el("div", { class: "list" }, files.map((f) => el("div", {}, icon("file"), el("span", {}, f.name),
      iconButton("trash", `Delete ${f.name}`, again(() => api("DELETE", `files/${f.id}`)))))),
    picker, el("div", {}, el("button", { class: "secondary", onclick: () => picker.click() }, "Add document")));

  const archive = el("section", {}, el("h3", {}, "Archived chats"),
    archived.chats.length ? el("div", { class: "list" }, archived.chats.map((c) => el("div", {}, el("span", {}, c.title),
      el("button", { class: "secondary", onclick: again(async () => { await api("PATCH", `chats/${c.id}`, { archived: false }); loadChats(); }) }, "Restore"))))
      : el("p", { class: "muted" }, "None."));

  const own = state.me.has_password;
  const password = el("form", { class: "list", onsubmit: guard(async (event) => {
    event.preventDefault();
    await api("POST", "me/password", Object.fromEntries(new FormData(event.target)));
    event.target.reset();
    await loadMe();
    toast("Password saved. Other devices are signed out.");
  }) }, own ? field("Current password", "current", input("", "password")) : "", field("New password", "new", input("", "password")),
  el("div", { class: "row" }, el("button", { class: "secondary" }, own ? "Change password" : "Set a password")));
  const google = state.me.google ? el("p", { class: "muted" }, "Google sign-in is connected.")
    : state.me.google_ready ? el("div", { class: "row" }, el("a", { class: "secondary", href: "/api/auth/google?connect=true" }, "Connect Google")) : "";

  const happened = { signed_in: "Signed in", sign_in_failed: "Wrong password tried", password_changed: "Password changed", password_reset: "Password reset by link", google_connected: "Google connected", two_step_on: "Two-step sign-in switched on", two_step_off: "Two-step sign-in switched off", data_downloaded: "Data downloaded", suspended: "Account suspended", restored: "Account restored", others_signed_out: "Signed out other devices", flight_booked: "Test flight booked", key_added: "Model key added", key_removed: "Model key removed" };
  const safety = el("section", {}, el("h3", {}, "Security"),
    el("p", { class: "muted" }, `Signed in on ${protection.devices} device${protection.devices === 1 ? "" : "s"}.`),
    el("div", { class: "list" }, protection.events.map((e) => el("div", {}, el("span", {}, happened[e.action] || e.action), el("span", { class: "muted" }, `${when(e.at)}${e.ip ? ` from ${e.ip}` : ""}`)))),
    protection.devices > 1 ? el("div", {}, el("button", { class: "secondary", onclick: again(() => api("POST", "me/sign-out-others")) }, "Sign out other devices")) : null);

  const shield = el("input", { type: "checkbox" });
  shield.checked = state.me.shield;
  shield.addEventListener("change", guard(async () => {
    await api("PATCH", "me", { shield: shield.checked });
    await loadMe();
  }));
  const privacy = el("section", {}, el("h3", {}, "Privacy shield"),
    el("label", { class: "check" }, shield, "Hide private details from the model"),
    el("p", { class: "muted" }, "Phone numbers, emails, card, Aadhaar and PAN numbers and keys are swapped for stand-ins before your text goes to the model, and put back in the reply. Pictures and web searches are not covered."));

  const twoStep = el("section", {}, el("h3", {}, "Two-step sign-in"),
    el("p", { class: "muted" }, state.me.two_step
      ? `On. Besides your password, Anu asks for a code from your authenticator app. Recovery codes left: ${state.me.recovery_left}.`
      : "Off. Add a code from an app such as Google Authenticator, so that a stolen password is not enough. Signing in with Google uses Google's own protection instead."),
    el("div", { class: "row" }, el("button", { class: "secondary", onclick: () => twoStepDialog(!state.me.two_step) }, state.me.two_step ? "Switch off" : "Switch on")));

  const account = el("section", {}, el("h3", {}, "Account"), el("p", { class: "muted" }, state.me.email), google, password,
    el("div", { class: "row" },
      el("button", { class: "secondary danger", onclick: deleteAccount }, "Delete account"),
      el("a", { class: "secondary", href: "/api/me/data", download: "" }, "Download my data"),
      el("button", { class: "secondary", onclick: guard(async () => { await api("POST", "logout"); location.href = "/"; }) }, "Sign out")));

  const alerts = el("input", { type: "checkbox" });
  alerts.checked = notifying();
  alerts.addEventListener("change", guard(async () => {
    localStorage.notify = alerts.checked ? "on" : "off";
    if (!alerts.checked) return;
    alerts.checked = await askToNotify();
    if (alerts.checked) notify("Notifications are on.", "test");
    else toast("Your browser is blocking notifications for this page. Allow them from the address bar.");
  }));
  const notifications = el("label", { class: "check" }, alerts, "Notify me when a reply is ready or something I track has news");

  const install = state.install ? el("div", { class: "row" }, el("button", { class: "secondary", onclick: guard(async () => {
    const offer = state.install;
    state.install = null; // browsers allow it to be shown once
    await offer.prompt();
  }) }, "Install Anu as an app")) : "";

  const pages = {
    General: [el("section", {}, el("label", {}, "Theme", theme), el("label", {}, "Season or your own look", season, el("small", {}, "Create > Theme for Anu makes one from your description. The movement stops by itself on a slow device or a low battery.")), voices.length ? el("label", {}, "Voice", voice) : "",
      $("mic").hidden ? "" : el("label", {}, "Language you dictate in", dictation), notifications, install)],
    Personalise: [el("section", {}, profile)],
    Memory: [memory],
    Files: [knowledge, archive],
    Models: [modelsPanel({ el, api, toast }, async (model) => {
      // What was just connected or picked is used from now on.
      localStorage.model = model;
      await loadMe();
      fillModels();
    })],
    Usage: [usagePanel({ el, api })],
    Security: [privacy, twoStep, safety, ...(state.me.admin ? [el("section", {}, el("h3", {}, "Admin"), el("a", { class: "secondary", href: "/admin" }, "Open the admin page"))] : []), account],
  };
  const body = el("div", { class: "settings-page" });
  const tabs = Object.keys(pages).map((name) => el("button", { type: "button", role: "tab", onclick: () => show(name) }, name));
  function show(name) {
    state.settingsTab = name;
    tabs.forEach((button) => button.setAttribute("aria-selected", String(button.textContent === name)));
    body.replaceChildren(...pages[name]);
  }
  openDialog("Settings", el("div", { class: "settings" }, el("nav", { role: "tablist" }, tabs), body));
  show(pages[state.settingsTab] ? state.settingsTab : "General");
  $("dialog").classList.add("wide");
});

// ---- tracking and tasks ----

const REPEATS = [[0, "Once"], [15, "Every 15 minutes"], [60, "Every hour"], [360, "Every 6 hours"], [1440, "Every day"], [10080, "Every week"]];
const when = (seconds) => new Date(seconds * 1000).toLocaleString([], { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

const openTasks = guard(async () => {
  const again = (fn) => guard(async (event) => { await fn(event); await refresh(); });
  const act = (task, action) => again(() => api("POST", `tasks/${task.id}/${action}`));
  const describe = (t) => {
    if (t.running) return "Checking now...";
    if (t.status === "active" && t.next_run * 1000 <= Date.now()) return t.failing ? "The last try failed. Trying again within 5 minutes" : "Starting within a few seconds";
    if (t.status === "done") return `Finished ${when(t.last_run)}`;
    if (t.status === "paused") return t.failing ? "Paused after several failures" : "Paused";
    const repeat = (REPEATS.find(([m]) => m === t.every_minutes) || [0, `Every ${t.every_minutes} minutes`])[1];
    return `${repeat}, next ${when(t.next_run)}${t.failing ? ". The last check failed" : ""}`;
  };
  const row = (t) => el("div", { class: "task" },
    el("div", {}, el("b", {}, t.prompt), el("p", { class: "muted" }, describe(t)), t.last ? el("p", { class: "last" }, t.last) : null),
    el("div", { class: "row" },
      t.last_run ? el("button", { class: "secondary", onclick: () => { closeDialog(); openChat(t.chat_id); } }, "Results") : null,
      iconButton("redo", "Run now", again(async () => { await api("POST", `tasks/${t.id}/run`); toast("Starting within a few seconds"); })),
      t.status === "active" ? iconButton("pause", "Pause", act(t, "pause")) : t.status === "paused" ? iconButton("play", "Resume", act(t, "resume")) : null,
      iconButton("trash", "Delete task", again(() => api("DELETE", `tasks/${t.id}`)))));
  const list = el("section");
  let shown = "";
  const refresh = async () => {
    const tasks = await api("GET", "tasks");
    const latest = JSON.stringify(tasks);
    if (latest === shown) return; // keeps focus and scrolling while nothing changes
    shown = latest;
    list.replaceChildren(...(tasks.length ? tasks.map(row) : [el("p", { class: "muted" }, "Nothing is being tracked yet.")]));
  };
  await refresh();
  const timer = setInterval(() => (list.isConnected && $("dialog").open ? refresh().catch(() => {}) : clearInterval(timer)), 4000);

  const prompt = el("textarea", { required: true, minlength: "5", maxlength: "1000", placeholder: "For example: check the price of Sony WH-1000XM5 headphones and alert me if it is below 25,000 rupees." });
  const start = el("input", { type: "datetime-local", required: true });
  const soon = new Date(Date.now() + 60000);
  start.value = new Date(soon - soon.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
  const repeat = el("select", {}, REPEATS.map(([minutes, label]) => el("option", { value: String(minutes) }, label)));
  repeat.value = "60";
  const form = el("form", { class: "list", onsubmit: again(async (event) => {
    event.preventDefault();
    await api("POST", "tasks", { prompt: prompt.value, start: new Date(start.value).toISOString(), every_minutes: Number(repeat.value) });
    await askToNotify();
    toast("Anu is on it");
  }) }, el("label", {}, "What should Anu watch or do?", prompt), el("label", {}, "Start", start), el("label", {}, "Repeat", repeat),
  el("div", { class: "row" }, el("button", { class: "primary" }, "Start tracking")));
  openDialog("Tracking and tasks", el("p", { class: "muted" }, "Runs while Anu is running on the server, even with this page closed."),
    state.me.web_search || state.me.live_prices ? "" : el("p", { class: "problem" },
      "Web access is off, so Anu can only track stocks, weather and currency. For flights, hotels, shops, trains or news, add TAVILY_API_KEY or SERPAPI_API_KEY to the .env file and restart Anu."),
    form, list);
});

/** Tell the user when a background task has something to report. */
async function watchTasks() {
  if (!state.me) return;
  const tasks = await api("GET", "tasks").catch(() => null);
  if (!tasks) return;
  // Remembered in the browser, so news that came while Anu was closed is still told.
  const seen = `runs:${state.me.email}`;
  const before = JSON.parse(localStorage.getItem(seen) || "null");
  localStorage.setItem(seen, JSON.stringify(Object.fromEntries(tasks.map((t) => [t.id, t.last_run]))));
  const fresh = before ? tasks.filter((t) => t.last_run > (before[t.id] || 0)) : [];
  if (fresh.length) loadChats();
  for (const t of fresh.filter((x) => !/^\W*no alert/i.test(x.last))) {
    toast(`Task update: ${t.last.slice(0, 120)}`);
    notify(t.last, t.id, () => openChat(t.chat_id));
  }
}

/** Say so when something new was saved about the user. */
async function announceMemory() {
  const memories = await api("GET", "memories").catch(() => null);
  if (!memories) return;
  const known = state.memories;
  state.memories = new Set(memories.map((m) => m.id));
  const fresh = known ? memories.filter((m) => m.active && !known.has(m.id)) : [];
  if (fresh.length) toast(`Saved to memory: ${fresh.map((m) => m.text).join("; ").slice(0, 140)}`);
}

/** Switches two-step sign-in on (password, scan, code, recovery codes) or off. */
function twoStepDialog(on) {
  const password = el("input", { type: "password", "aria-label": "Password", placeholder: "Your password", autocomplete: "current-password" });
  const own = state.me.has_password;
  const back = () => openSettings("Security");
  openDialog(on ? "Switch on two-step sign-in" : "Switch off two-step sign-in", el("form", { class: "list", onsubmit: guard(async (event) => {
    event.preventDefault();
    if (on) return showCode(await api("POST", "me/two-step/start", { password: password.value }));
    await api("POST", "me/two-step/off", { password: password.value });
    await loadMe();
    toast("Two-step sign-in is off.");
    back();
  }) }, own ? el("p", {}, "Enter your password to go on.") : "", own ? password : "",
  el("div", { class: "row" }, el("button", { type: "button", class: "secondary", onclick: back }, "Cancel"), el("button", { class: "primary" }, "Continue"))));

  function showCode({ qr, secret, token }) {
    const code = el("input", { "aria-label": "Code", placeholder: "6-digit code", inputmode: "numeric", autocomplete: "one-time-code", maxlength: "7", required: true });
    openDialog("Scan this with your app", el("form", { class: "list", onsubmit: guard(async (event) => {
      event.preventDefault();
      const { codes } = await api("POST", "me/two-step", { token, code: code.value });
      await loadMe();
      showRecovery(codes);
    }) }, el("img", { class: "qr", alt: "QR code for your authenticator app", src: `data:image/svg+xml;utf8,${encodeURIComponent(qr)}` }),
    el("p", { class: "muted" }, "Cannot scan? Type this key in the app: ", el("code", {}, secret.match(/.{1,4}/g).join(" "))),
    code, el("div", { class: "row" }, el("button", { type: "button", class: "secondary", onclick: back }, "Cancel"), el("button", { class: "primary" }, "Switch on"))));
    code.focus();
  }

  function showRecovery(codes) {
    openDialog("Keep these recovery codes", el("p", {}, "If you lose your phone, each of these signs you in once. They are not shown again."),
      el("pre", { class: "codes" }, codes.join("\n")),
      el("div", { class: "row" }, el("button", { class: "secondary", onclick: () => copy(codes.join("\n")) }, "Copy"), el("button", { class: "primary", onclick: back }, "I saved them")));
  }
}

function deleteAccount() {
  const own = state.me.has_password;
  const input = el("input", { type: "password", "aria-label": "Password", placeholder: "Your password", autocomplete: "current-password" });
  openDialog("Delete account?", el("p", {}, `All chats, files and memories will be gone for good.${own ? " Enter your password to go on." : ""}`), own ? input : "",
    el("div", { class: "row" }, el("button", { class: "secondary", onclick: closeDialog }, "Cancel"),
      el("button", { class: "secondary danger", onclick: guard(async () => {
        await api("POST", "me/delete", { password: input.value });
        location.href = "/";
      }) }, "Delete everything")));
}

// ---- dictation ----

const DICTATION = [
  "en-IN", "hi-IN", "bn-IN", "mr-IN", "te-IN", "ta-IN", "gu-IN", "kn-IN", "ml-IN", "pa-IN", "ur-IN",
  "ar-SA", "de-DE", "es-ES", "fr-FR", "id-ID", "it-IT", "ja-JP", "ko-KR", "pt-BR", "ru-RU", "th-TH", "tr-TR", "vi-VN", "zh-CN",
];

function setupMic() {
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!Recognition) return;
  $("mic").hidden = false;
  let active = null;
  $("mic").addEventListener("click", () => {
    if (active) return active.stop();
    silence(); // so Anu does not dictate to itself
    const before = $("input").value;
    active = new Recognition();
    active.lang = localStorage.dictation || navigator.language;
    active.interimResults = true;
    active.continuous = true;
    active.onresult = (event) => {
      const heard = [...event.results].map((r) => r[0].transcript).join("");
      $("input").value = `${before} ${heard}`.trim();
      resizeInput();
    };
    active.onerror = (event) => toast(event.error === "not-allowed" ? "Microphone access was refused." : "Dictation stopped.");
    active.onend = () => { active = null; $("mic").classList.remove("listening"); };
    active.start();
    $("mic").classList.add("listening");
  });
}

// ---- sign in ----

// One form with four faces: sign in, create an account, forgotten and new password.
const AUTH = {
  in: { title: "Sign in to Anu", button: "Sign in", switch: "Create a new account", show: ["email", "password"], path: "login" },
  up: { title: "Create your Anu account", button: "Create account", switch: "I already have an account", show: ["name", "email", "password"], path: "signup" },
  code: { title: "One more step", button: "Sign in", switch: "Back to sign in", show: ["code"], path: "login" },
  forgot: { title: "Forgot your password?", button: "Send a reset link", switch: "Back to sign in", show: ["email"], path: "password/forgot" },
  reset: { title: "Choose a new password", button: "Save password", switch: "Back to sign in", show: ["new"], path: "password/reset" },
};
const RETURNED = {
  "signin=cancelled": "Google sign-in was cancelled.",
  "signin=failed": "Google sign-in did not work. Please try again.",
  "signin=exists": "This email already has an account. Sign in with its password, then connect Google in Settings.",
  "signin=suspended": "This account is suspended. Please contact the owner of this Anu.",
  "signin=closed": "New accounts are closed.",
  "google=connected": "Google is connected. You can sign in with it now.",
  "google=address": "Open Anu at its main address, usually http://localhost:8000, and connect Google there.",
  "google=mismatch": "Pick the Google account with the same email as your Anu account.",
};
let authMode = "in";
let resetToken = "";
let authOptions = {};

function showAuth() {
  state.me = null;
  $("app").hidden = true;
  $("auth").hidden = false;
  if ($("dialog").open) closeDialog();
}

function authFace(mode, note = "") {
  authMode = mode;
  const face = AUTH[mode];
  $("auth-title").textContent = face.title;
  $("auth-submit").textContent = face.button;
  $("auth-switch").textContent = face.switch;
  for (const label of $("auth-form").querySelectorAll("label")) {
    const input = label.querySelector("input");
    label.hidden = !face.show.includes(input.name);
    input.disabled = label.hidden; // hidden fields must not block or be sent
  }
  $("auth-form").password.autocomplete = mode === "up" ? "new-password" : "current-password";
  $("auth-forgot").hidden = mode !== "in" || !authOptions.reset;
  $("auth-google").hidden = !authOptions.google || !["in", "up"].includes(mode);
  $("auth-switch").hidden = mode === "in" && authOptions.signup === false;
  $("auth-error").textContent = "";
  $("auth-note").textContent = note;
}

function setupAuth() {
  // A reset link pasted into a tab that is already open changes only the hash.
  addEventListener("hashchange", () => { if (location.hash.startsWith("#reset=")) location.reload(); });
  // What a reset link or Google brought back. Taken off the address bar at once.
  const came = location.hash.slice(1);
  if (came) history.replaceState(null, "", location.pathname);
  if (came.startsWith("reset=")) resetToken = came.slice(6);
  authFace(resetToken ? "reset" : "in");
  api("GET", "auth/options").then((found) => {
    authOptions = found;
    authFace(authMode);
    if (RETURNED[came] && !state.me) $("auth-error").textContent = RETURNED[came];
  }).catch(() => {});

  $("auth-switch").addEventListener("click", () => authFace(authMode === "in" ? "up" : "in"));
  $("auth-forgot").addEventListener("click", () => authFace("forgot"));
  $("auth-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    $("auth-submit").disabled = true;
    const mode = authMode;
    const data = Object.fromEntries(new FormData(event.target));
    // The code goes together with what was typed on the first page.
    if (mode === "code") Object.assign(data, { email: event.target.email.value, password: event.target.password.value });
    if (mode === "reset") data.token = resetToken;
    if (mode === "forgot") data.email = data.email.trim();
    try {
      const reply = await api("POST", AUTH[mode].path, data);
      if (reply.second_step) {
        authFace("code");
        event.target.code.value = "";
        event.target.code.focus();
        $("auth-submit").disabled = false;
        return;
      }
      event.target.reset();
      if (reply.sign_in) {
        resetToken = "";
        authFace("in", "Your new password is saved. Sign in with it and your code.");
      } else if (mode === "forgot") {
        authFace("in", authOptions.reset === "mail" ? "If that account exists, a reset link is on its way to its mail."
          : "If that account exists, its reset link is now shown in the window where Anu is running.");
      } else {
        resetToken = "";
        await start();
      }
    } catch (error) {
      $("auth-error").textContent = error.message;
    }
    $("auth-submit").disabled = false;
  });
}

// ---- start ----

const IDEAS = [ // title, message, what /me must report for it to work, and what it makes
  ["Create an image", "A cosy tea stall in the hills at sunrise, watercolour style.", "images", "image"],
  ["Find a flight", "Find the cheapest flight from Delhi to Mumbai next Friday.", "live_prices"],
  ["Quiz me", "The solar system, for class 8.", "", "quiz"],
  ["Make a post", "Instagram post for my tea café: ginger chai and samosas on a rainy evening.", "", "instagram"],
  ["Make slides", "A 7-slide presentation for my college class on how UPI changed small shops in India.", "", "slides"],
  ["Track a stock", "Track the Infosys share price every hour and alert me if it moves more than 2% in a day."],
];

const IDEA_ICONS = { "Create an image": "image", "Find a flight": "search", "Quiz me": "quiz", "Make a post": "spark", "Make slides": "slides", "Track a stock": "clock" };

function greeting(name) {
  const hour = new Date().getHours();
  const part = hour < 5 ? "evening" : hour < 12 ? "morning" : hour < 17 ? "afternoon" : "evening";
  return name ? `Good ${part}, ${name}` : `Good ${part}`;
}

/** Anu's own models, then the one picked for each key the user added. */
function fillModels() {
  const name = (m, i) => (!i ? "Anu" : m === "openrouter/free" ? "Any free model" : m.split("/").pop().replace(":free", " (free)"));
  const all = [...state.me.models.map((id, i) => ({ id, label: name(id, i) })), ...state.me.own_models];
  $("model").replaceChildren(...all.map((m) => el("option", { value: m.id }, m.label)));
  if (all.some((m) => m.id === localStorage.model)) $("model").value = localStorage.model;
  $("notice").hidden = state.me.model_ready;
}

async function loadMe() {
  state.me = await api("GET", "me");
  const name = state.me.name.split(" ")[0];
  $("account-name").textContent = state.me.name || state.me.email;
  $("greeting").textContent = greeting(name);
  drawStyle();
  $("ideas").replaceChildren(...IDEAS.filter(([, , needs]) => !needs || state.me[needs]).map(([title, text, , make]) =>
    el("button", { type: "button", onclick: () => {
      $("input").value = text;
      resizeInput();
      setMake(make || "");
      submit();
    } }, el("span", { class: "badge" }, icon(IDEA_ICONS[title] || "learn")), el("b", {}, title), el("span", {}, text))));
}

async function start() {
  await loadMe();
  $("auth").hidden = true;
  $("app").hidden = false;
  fillModels();
  $("notice").textContent = "Anu has no model key yet. Add OPENROUTER_API_KEY to the .env file, or your own key in Settings > Models.";
  toggleSidebar(innerWidth > 760);
  loadChats();
  watchTasks();
  watchReview();
  state.memories = null;
  announceMemory(); // notes what is already there
  await loadProjects();
  route();
}

function route() {
  const [, kind, id] = location.pathname.split("/");
  if (kind === "c" && id) openChat(id, false);
  else if (kind === "p" && id) openProject(id, false);
  else newChat(false);
}

async function showShared(id) {
  $("app").hidden = false;
  $("app").classList.add("closed");
  for (const part of ["side-open", "model", "bottom", "welcome", "season"]) $(part).hidden = true;
  try {
    const chat = await api("GET", `shared/${encodeURIComponent(id)}`);
    document.title = `${chat.title} - Anu`;
    $("messages").replaceChildren(el("h1", {}, chat.title), el("p", { class: "muted" }, "A shared chat, read only."), el("br"),
      ...chat.messages.map((m) => m.role === "user" ? userMessage(m) : assistantMessage(m)));
  } catch (error) {
    $("messages").replaceChildren(el("p", { class: "problem" }, error.message));
  }
}

function setup() {
  addEventListener("beforeinstallprompt", (event) => { event.preventDefault(); state.install = event; });
  document.querySelectorAll("[data-icon]").forEach((node) => node.append(icon(node.dataset.icon)));
  showLook();
  const [, kind, id] = location.pathname.split("/");
  if (kind === "share") return showShared(id);
  const came = location.hash;
  setupAuth();
  setupMic();
  setupVoice();
  setupQuoting();
  for (const [id, makers] of [["create", CREATE], ["learn", MAKERS]]) {
    $(id).addEventListener("click", () => {
      if (!$("menu").hidden) return void ($("menu").hidden = true);
      const pick = (make) => () => { setMake(make); $("input").focus(); };
      openMenu($(id), [
        ...Object.entries(makers).filter(([make]) => make !== "image" || state.me.images).map(([make, [sign, label]]) => [sign, label, pick(make)]),
        ...(state.make in makers ? [["close", "Back to normal chat", pick("")]] : []),
      ]);
    });
  }

  $("style").addEventListener("click", () => {
    if (!$("menu").hidden) return void ($("menu").hidden = true);
    openMenu($("style"), Object.entries(STYLES).map(([style, [label]]) =>
      [style === (state.me.style || "") ? "check" : "tone", label, () => setStyle(style)]));
  });

  $("composer").addEventListener("submit", (event) => {
    event.preventDefault();
    if (streaming()) {
      silence();
      state.live.get(state.chat.id).stopping = true;
      guard(() => api("POST", `chats/${state.chat.id}/stop`))();
    }
    else submit();
  });
  $("input").addEventListener("input", () => {
    resizeInput();
    if ($("input").value === "/") promptMenu();
    if ($("input").value === "/usage") { $("input").value = ""; openSettings("Usage"); }
  });
  $("input").addEventListener("keydown", (event) => {
    // Only while the box is empty, so Tab still moves on as usual otherwise.
    if (event.key === "Tab" && !event.shiftKey && state.hint && !$("input").value) {
      event.preventDefault();
      $("input").value = state.hint;
      resizeInput();
      return;
    }
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing && innerWidth > 760) {
      event.preventDefault();
      submit();
    }
  });
  $("input").addEventListener("paste", (event) => {
    if (event.clipboardData.files.length) { event.preventDefault(); addFiles(event.clipboardData.files); }
  });
  $("attach").addEventListener("click", () => $("file").click());
  $("file").addEventListener("change", () => { addFiles($("file").files); $("file").value = ""; });
  addEventListener("dragover", (event) => { event.preventDefault(); $("composer").classList.add("drop"); });
  addEventListener("dragleave", (event) => { if (!event.relatedTarget) $("composer").classList.remove("drop"); });
  addEventListener("drop", (event) => {
    event.preventDefault();
    $("composer").classList.remove("drop");
    if (state.me && !$("dialog").open) addFiles(event.dataTransfer.files);
  });

  $("model").addEventListener("change", () => { localStorage.model = $("model").value; });
  $("new-chat").addEventListener("click", () => newChat());
  $("open-settings").addEventListener("click", () => openSettings());
  $("open-library").addEventListener("click", () => openLibrary());
  $("crumb").addEventListener("click", () => openProject(state.chat.project_id));
  $("open-tasks").addEventListener("click", openTasks);
  setInterval(watchTasks, 30000);
  $("open-review").addEventListener("click", reviewing);
  setInterval(watchReview, 300000);
  $("share").addEventListener("click", () => shareDialog(state.chat));
  $("chat-menu").addEventListener("click", (event) => chatMenu(event.currentTarget, state.chat));
  $("side-open").addEventListener("click", () => toggleSidebar(true));
  $("side-close").addEventListener("click", () => toggleSidebar(false));
  $("scrim").addEventListener("click", () => toggleSidebar(false));
  $("jump").addEventListener("click", toBottom);
  $("scroll").addEventListener("scroll", () => { $("jump").hidden = nearBottom(); });
  let timer;
  $("search").addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(loadChats, 250); });
  addEventListener("click", (event) => {
    if (!$("menu").hidden && !event.target.closest("#menu, [aria-label^='Options for'], #chat-menu, #create, #learn, #style, [aria-label='Download this reply']")) $("menu").hidden = true;
  });
  addEventListener("popstate", route);
  addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.shiftKey && event.key.toLowerCase() === "o") { event.preventDefault(); newChat(); }
    if ((event.ctrlKey || event.metaKey) && event.key === "k") { event.preventDefault(); toggleSidebar(true); $("search").focus(); }
  });
  if (resetToken) return showAuth();
  start().then(() => { if (came.startsWith("#google=")) toast(RETURNED[came.slice(1)]); })
    .catch((error) => { showAuth(); if (error.status !== 401) $("auth-error").textContent = error.message; });
}

setup();
