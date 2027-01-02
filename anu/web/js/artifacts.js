// Documents, spreadsheets, web pages and code, opened in a panel beside the chat.

const edits = new Map(); // artifact id -> content the user changed, until the page reloads

const KINDS = {
  document: { label: "Document", sign: "file", saves: ["pdf", "docx", "md"] },
  spreadsheet: { label: "Spreadsheet", sign: "cards", saves: ["xlsx", "pdf"] },
  html: { label: "Web page", sign: "box", saves: ["html"] },
  code: { label: "Code", sign: "flow", saves: ["code"] },
};
export const FORMATS = { pdf: "PDF", docx: "Word", xlsx: "Excel", md: "Markdown", html: "HTML", code: "File" };
const ENDINGS = { python: "py", javascript: "js", typescript: "ts", java: "java", c: "c", cpp: "cpp", sql: "sql", css: "css", json: "json", bash: "sh" };

export function download(blob, name) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
}

/** Saves Markdown, HTML or code in the chosen format. PDF, Word and Excel are made by the server. */
export async function exportAs(ui, { title, content, language }, format) {
  const name = title.replace(/[\x00-\x1f<>:"/\\|?*]+/g, " ").trim().slice(0, 60) || "document";
  if (["md", "html", "code"].includes(format)) {
    const ending = format === "code" ? ENDINGS[language?.toLowerCase()] || "txt" : format;
    return download(new Blob([content], { type: "text/plain" }), `${name}.${ending}`);
  }
  try {
    const response = await ui.request("POST", "export", { title, content, format });
    download(await response.blob(), `${name}.${format}`);
  } catch (error) {
    ui.toast(error.message);
  }
}

const current = (card) => ({ ...card, content: edits.get(card.id) ?? card.content });

const saveButtons = (ui, card) => KINDS[card.kind].saves.map((format) =>
  ui.el("button", { type: "button", class: "secondary", "data-save": format, onclick: () => exportAs(ui, current(card), format) },
    ui.icon("save"), FORMATS[format]));

export function artifactCard(card, ui) {
  const { el, icon } = ui;
  const kind = KINDS[card.kind];
  return el("section", { class: "artifact", "aria-label": card.title },
    el("button", { type: "button", class: "open", onclick: () => openPanel(card, ui) },
      icon(kind.sign), el("span", {}, el("b", { dir: "auto" }, card.title), el("small", {}, `${kind.label} · open`))),
    el("div", { class: "saves" }, saveButtons(ui, card)));
}

export function closePanel() {
  document.getElementById("panel").hidden = true;
  document.getElementById("panel").replaceChildren();
}

/** A web page runs in a locked frame: it cannot reach Anu, its cookie or the internet. */
function webPage(el, html) {
  const frame = el("iframe", { name: "artifact-preview", title: "Preview" });
  frame.setAttribute("sandbox", "allow-scripts");
  const field = el("textarea", { name: "html", hidden: true });
  field.value = html;
  const form = el("form", { method: "post", action: "/api/preview", target: "artifact-preview", enctype: "multipart/form-data", hidden: true }, field);
  queueMicrotask(() => form.submit());
  return [frame, form];
}

function view(card, ui) {
  const { el } = ui;
  const { content } = current(card);
  if (card.kind === "html") return webPage(el, content);
  if (card.kind === "code") return [el("pre", {}, el("code", {}, content))];
  const page = el("div", { class: "md page", dir: "auto" });
  ui.renderMarkdown(page, content);
  return [page];
}

export function openPanel(card, ui) {
  const { el } = ui;
  const panel = document.getElementById("panel");
  const body = el("div", { class: "panel-body" });
  const tabs = ["Preview", "Edit"].map((name) => el("button", { type: "button", role: "tab", onclick: () => show(name) }, name));
  function show(name) {
    tabs.forEach((tab) => tab.setAttribute("aria-selected", String(tab.textContent === name)));
    if (name === "Preview") return body.replaceChildren(...view(card, ui));
    const box = el("textarea", { "aria-label": "Content", spellcheck: "true", oninput: () => edits.set(card.id, box.value) });
    box.value = current(card).content;
    body.replaceChildren(box);
  }
  panel.replaceChildren(
    el("header", {}, el("h2", { dir: "auto" }, card.title),
      ui.iconButton("copy", "Copy", () => ui.copy(current(card).content)),
      ui.iconButton("close", "Close panel", closePanel)),
    el("div", { class: "panel-tools" }, el("div", { role: "tablist" }, tabs), el("div", { class: "saves" }, saveButtons(ui, card))),
    body,
    el("p", { class: "fine" }, "Your edits are used in downloads. Download before reloading the page."));
  panel.hidden = false;
  panel.onkeydown = (event) => { if (event.key === "Escape") closePanel(); };
  show("Preview");
}
