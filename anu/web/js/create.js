// Posts, messages and ideas. The user changes, saves and sends them; Anu never does.

import { download } from "./artifacts.js";
import { COLOURS, drawPost, loadPicture, LOOKS, SHAPES } from "./design.js";
import { theme } from "./seasons.js";
import { slides } from "./slides.js";

const kept = new Map(); // card id -> what the user changed, until the page reloads
const VIEWS = { post, messages, ideas, slides, theme };
const SIGNS = { post: "image", messages: "tone", ideas: "idea", slides: "slides", theme: "palette" };
export const CREATED = new Set(Object.keys(VIEWS));

export function createCard(card, ui) {
  if (!kept.has(card.id)) kept.set(card.id, { ...structuredClone(card), at: 0 });
  const body = ui.el("div", { class: `made ${card.type}` });
  VIEWS[card.type](kept.get(card.id), body, ui);
  return ui.el("section", { class: "learn", "aria-label": card.title },
    ui.el("h3", { dir: "auto" }, ui.icon(SIGNS[card.type]), card.title), body);
}

const button = (ui, sign, label, onclick, cls = "secondary") =>
  ui.el("button", { type: "button", class: `${cls} with-icon`, onclick }, ui.icon(sign), label);
const link = (ui, sign, label, props, cls = "secondary") =>
  ui.el("a", { class: `${cls} with-icon`, target: "_blank", rel: "noopener noreferrer", ...props }, ui.icon(sign), label);

/** The sharing sheet of the phone or computer, which can hand things to Instagram. */
async function share(ui, what) {
  try {
    await navigator.share(what);
  } catch (error) {
    if (error.name !== "AbortError") ui.toast("Your browser could not share this. Save it instead.");
  }
}
const png = (blob, name) => new File([blob], name, { type: "image/png" });
const sharesPictures = () => Boolean(navigator.canShare?.({ files: [png(new Blob(["x"]), "a.png")] }));

// ---- Instagram post ----

function post(s, body, ui) {
  const { el } = ui;
  const canvas = el("canvas", { role: "img" });
  const count = el("span", { class: "muted", "aria-live": "polite" });
  const words = el("div", { class: "words" });
  const many = s.slides.length > 1;
  const tags = s.hashtags.map((t) => `#${t}`).join(" ");
  s.full ??= [s.caption, tags].filter(Boolean).join("\n\n");

  const draw = () => {
    drawPost(canvas, s, s.at, s.img || null);
    canvas.setAttribute("aria-label", `Preview: ${s.slides[s.at].headline}`);
    count.textContent = `${s.at + 1} of ${s.slides.length}`;
  };
  const go = (step) => () => {
    s.at = (s.at + step + s.slides.length) % s.slides.length;
    fields();
    draw();
  };
  const usePicture = async (src) => {
    s.img = await loadPicture(src);
    if (!s.img && src) ui.toast("That picture could not be opened.");
    draw();
  };

  const field = (label, value, limit, set, long) => {
    const box = el(long ? "textarea" : "input", { dir: "auto", maxlength: String(limit), oninput: () => { set(box.value); draw(); } });
    box.value = value;
    return el("label", {}, label, box);
  };
  function fields() {
    const slide = s.slides[s.at];
    words.replaceChildren(
      field("Headline", slide.headline, 90, (v) => { slide.headline = v; }),
      field("Text", slide.text, 240, (v) => { slide.text = v; }, true),
      field("Your name or handle", s.brand, 40, (v) => { s.brand = v; }));
  }
  const pick = (key, choices, label) => {
    const menu = el("select", { onchange: () => { s[key] = menu.value; draw(); } }, Object.entries(choices).map(([value, name]) => el("option", { value }, name)));
    menu.value = s[key];
    return el("label", {}, label, menu);
  };
  const swatches = el("div", { class: "swatches", role: "group", "aria-label": "Colours" }, Object.entries(COLOURS).map(([name, [dark, , accent]]) => {
    const dot = el("button", { type: "button", "aria-label": name, title: name, "aria-pressed": String(s.colour === name), onclick: () => {
      s.colour = name;
      for (const other of swatches.children) other.setAttribute("aria-pressed", String(other === dot));
      draw();
    } });
    dot.style.background = `linear-gradient(135deg, ${dark} 50%, ${accent} 50%)`;
    return dot;
  }));

  // The photo is read on this device and goes nowhere.
  const file = el("input", { type: "file", accept: "image/*", hidden: true, onchange: () => { if (file.files[0]) usePicture(URL.createObjectURL(file.files[0])); file.value = ""; } });
  const pictures = async () => {
    const out = [];
    const page = document.createElement("canvas");
    for (let i = 0; i < s.slides.length; i++) {
      drawPost(page, s, i, s.img || null);
      const blob = await new Promise((done) => page.toBlob(done, "image/png"));
      const name = s.title.replace(/[^\p{L}\p{M}\p{N} -]/gu, "").trim().slice(0, 50) || "post";
      out.push(png(blob, `${name}${many ? ` ${i + 1}` : ""}.png`));
    }
    return out;
  };
  const caption = el("textarea", { class: "caption", dir: "auto", rows: "7", maxlength: "2200", "aria-label": "Caption", oninput: () => { s.full = caption.value; } });
  caption.value = s.full;

  body.append(
    el("div", { class: "design" },
      el("div", { class: "stage" }, canvas,
        many ? el("div", { class: "pager" }, ui.iconButton("left", "Previous picture", go(-1)), count, ui.iconButton("right", "Next picture", go(1))) : null),
      el("div", { class: "controls" },
        el("div", { class: "pair" }, pick("look", LOOKS, "Look"), pick("shape", SHAPES, "Shape")), swatches, words,
        el("div", { class: "row start" }, file, button(ui, "image", "Use my photo", () => file.click()),
          button(ui, "close", "No photo", () => { s.img = null; draw(); })))),
    el("label", { class: "under" }, "Caption", caption),
    el("div", { class: "row start" },
      button(ui, "save", many ? "Save all pictures" : "Save picture", async () => { for (const f of await pictures()) download(f, f.name); }, "primary"),
      button(ui, "copy", "Copy caption", () => ui.copy(s.full)),
      sharesPictures() ? button(ui, "share", "Share", async () => { ui.copy(s.full); await share(ui, { files: await pictures(), text: s.full }); }) : null,
      link(ui, "up", "Open Instagram", { href: "https://www.instagram.com/" })),
    el("p", { class: "fine left" }, "Instagram takes posts only from you: save the picture, copy the caption, then post it there."));
  fields();
  draw();
  if (s.file && s.img === undefined) loadPicture(`/api/files/${s.file}`).then((img) => { s.img = img; draw(); });
}

// ---- messages ----

function messages(s, body, ui) {
  const { el } = ui;
  const mail = s.channel === "email";
  body.append(...s.drafts.map((d) => {
    const goes = [];
    const update = () => goes.forEach(([node, address]) => { node.href = address(); });
    const box = el("textarea", { dir: "auto", rows: String(Math.min(14, 3 + Math.ceil(d.text.length / 60) + d.text.split("\n").length)), "aria-label": `${d.label} message`, oninput: () => { d.text = box.value; update(); } });
    box.value = d.text;
    const subject = el("input", { dir: "auto", "aria-label": "Subject", maxlength: "150", oninput: () => { d.subject = subject.value; update(); } });
    subject.value = d.subject;
    const go = (label, address, cls) => {
      // Long texts do not fit in a link, so they are copied as well.
      const node = link(ui, "up", label, { href: address(), onclick: () => { if (address().length > 1900) { ui.copy(d.text); ui.toast("Copied too. If the text is cut off, paste it."); } } }, cls);
      goes.push([node, address]);
      return node;
    };
    const say = encodeURIComponent;
    return el("section", { class: "draft" }, el("b", {}, d.label), mail ? subject : null, box,
      el("div", { class: "row start" },
        ...(mail ? [
          go("Open in Gmail", () => `https://mail.google.com/mail/?view=cm&fs=1&su=${say(d.subject)}&body=${say(d.text)}`, "primary"),
          go("Other mail app", () => `mailto:?subject=${say(d.subject)}&body=${say(d.text)}`),
        ] : [go("Open in WhatsApp", () => `https://wa.me/?text=${say(d.text)}`, "primary")]),
        button(ui, "copy", "Copy", () => ui.copy(mail && d.subject ? `${d.subject}\n\n${d.text}` : d.text)),
        navigator.share && !mail ? button(ui, "share", "Share", () => share(ui, { text: d.text })) : null));
  }), el("p", { class: "fine left" }, mail ? "You add the address and press Send." : "You choose the chat and press Send in WhatsApp."));
}

// ---- ideas ----

const KINDS = { safe: "Safe bet", fresh: "Fresh take", wild: "Wild card" };

function ideas(s, body, ui) {
  const { el } = ui;
  body.append(el("div", { class: "ideas-made" }, s.ideas.map((idea) => el("article", { class: idea.kind },
    el("small", {}, KINDS[idea.kind]), el("b", { dir: "auto" }, idea.name), el("p", { dir: "auto" }, idea.pitch),
    el("p", { class: "muted", dir: "auto" }, "Start: ", idea.first_step),
    button(ui, "reply", "Build on this", () => ui.suggest(`Take the idea "${idea.name}" further: make a clear plan with steps, cost and risks.`))))));
}
