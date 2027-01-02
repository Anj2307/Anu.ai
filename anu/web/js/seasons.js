// How Anu looks: the season outside, or a look the user described. On the home and sign-in
// pages something falls, rises or twinkles. Only `transform` and `opacity` are animated, which
// the graphics chip does alone, and nothing is drawn in a chat or behind a hidden page.

export const SEASONS = { auto: "Automatic", winter: "Winter snow", spring: "Spring petals", summer: "Summer glow", monsoon: "Monsoon rain", autumn: "Autumn leaves", off: "Off" };

const SOUTH = /^(Australia|Antarctica)\/|Auckland|Chatham|Johannesburg|Harare|Maputo|Windhoek|Gaborone|Sao_Paulo|Buenos_Aires|Argentina|Santiago|Montevideo|Asuncion|Fiji/;
const INDIAN = /Kolkata|Calcutta|Dhaka|Kathmandu|Katmandu|Colombo|Karachi|Thimphu/;
const WORLD = ["winter", "winter", "spring", "spring", "spring", "summer", "summer", "summer", "autumn", "autumn", "autumn", "winter"];
const INDIA = ["winter", "winter", "spring", "spring", "summer", "summer", "monsoon", "monsoon", "monsoon", "autumn", "autumn", "winter"];

/** The season at a place, known from the time zone of the device. */
export function seasonAt(date, zone) {
  const month = date.getMonth();
  if (INDIAN.test(zone)) return INDIA[month];
  return WORLD[SOUTH.test(zone) ? (month + 6) % 12 : month];
}
export const seasonNow = () => seasonAt(new Date(), Intl.DateTimeFormat().resolvedOptions().timeZone || "");

const PIECES = { // how many, size in px, seconds to cross the page, sideways drift in % of its width
  dot: { count: 36, size: [5, 14], time: [12, 24], drift: [-7, 9] },
  flake: { count: 16, size: [10, 20], time: [13, 24], drift: [-7, 9] },
  petal: { count: 13, size: [10, 18], time: [13, 24], drift: [6, 26] },
  leaf: { count: 12, size: [14, 24], time: [12, 22], drift: [-22, 10] },
  rain: { count: 28, size: [14, 30], time: [0.9, 1.7], drift: [-4, -4] },
  glow: { count: 15, size: [5, 12], time: [16, 30], drift: [-8, 8] },
  bubble: { count: 14, size: [8, 26], time: [14, 28], drift: [-6, 6] },
  star: { count: 22, size: [5, 13], time: [14, 26], drift: [-5, 5] },
  heart: { count: 12, size: [10, 20], time: [14, 26], drift: [-8, 8] },
  confetti: { count: 18, size: [7, 12], time: [7, 13], drift: [-10, 10] },
};
const LOOKS = {
  winter: { piece: "dot", move: "fall" },
  spring: { piece: "petal", move: "fall" },
  summer: { piece: "glow", move: "rise" },
  monsoon: { piece: "rain", move: "fall" },
  autumn: { piece: "leaf", move: "fall" },
};
const AMOUNT = { few: 0.5, some: 1, many: 1.5 };
const PACE = { slow: 1, medium: 0.7, fast: 0.45 };
const between = ([low, high], share = Math.random()) => low + (high - low) * share;

/** Fills a `.season` box with the moving pieces of a look. */
export function fill(place, look, share = 1) {
  const kind = PIECES[look?.piece];
  const count = kind && !slow ? Math.round(kind.count * (AMOUNT[look.amount] || 1) * share) : 0;
  place.dataset.piece = kind ? look.piece : "";
  place.dataset.move = look?.move || "";
  place.replaceChildren(...Array.from({ length: count }, () => {
    const node = document.createElement("i");
    node.append(document.createElement("b"));
    const near = Math.random(); // near ones are larger and faster
    const time = look.move === "twinkle" ? between([2.5, 7]) : between(kind.time, 1 - near) * (PACE[look.speed] || 1);
    const set = (name, value) => node.style.setProperty(name, value);
    set("left", `${between(look.move === "twinkle" ? [1, 98] : [-12, 108]).toFixed(1)}%`);
    if (look.move === "twinkle") set("top", `${between([2, 96]).toFixed(1)}%`);
    set("--size", `${between(kind.size, near).toFixed(1)}px`);
    set("--drift", `${between(kind.drift).toFixed(1)}cqw`);
    set("--time", `${time.toFixed(1)}s`);
    set("--start", `${(-Math.random() * time).toFixed(1)}s`); // already under way at the start
    set("--sway", `${between([2.5, 5]).toFixed(1)}s`);
    set("--clear", between([0.45, 0.95], near).toFixed(2));
    return node;
  }));
}

const HEX = /^#[0-9a-f]{6}$/;
export function paint(node, colours) {
  for (const [name, value] of Object.entries(colours)) if (HEX.test(value) && /^[a-z0-9-]+$/.test(name)) node.style.setProperty(`--${name}`, value);
}

/** The look the user made and is keeping on this device. */
export function ownLook() {
  try {
    const look = JSON.parse(localStorage.look || "null");
    return look?.colours ? look : null;
  } catch { return null; }
}

let slow = false, watching = false;

/** Shows what is chosen: a season, "mine" for the user's own look, or nothing. */
export function showLook() {
  const root = document.documentElement;
  const own = localStorage.season === "mine" ? ownLook() : null;
  const season = own ? "" : localStorage.season in SEASONS && localStorage.season !== "auto" ? localStorage.season : seasonNow();
  root.removeAttribute("style");
  const theme = own ? (own.dark ? "dark" : "light") : localStorage.theme;
  if (theme === "light" || theme === "dark") root.dataset.theme = theme;
  else delete root.dataset.theme;
  if (season in LOOKS) root.dataset.season = season;
  else delete root.dataset.season;
  if (own) paint(root, own.colours);
  for (const place of document.querySelectorAll("#season, #auth > .season")) fill(place, own || LOOKS[season], innerWidth < 760 ? 0.55 : 1);
  if (!watching) watch();
}

/** Rests after a minute without anyone there, or while another window is in use. */
const REST = 60_000;
function rest() {
  let timer, still = false;
  const set = (now) => { if (still !== now) document.documentElement.classList.toggle("still", still = now); };
  const wake = () => { set(false); clearTimeout(timer); timer = setTimeout(() => set(true), REST); };
  for (const type of ["pointermove", "pointerdown", "keydown", "focus"]) addEventListener(type, wake, { passive: true });
  addEventListener("blur", () => set(true));
  wake();
}

/** Decoration must never make Anu slow: it stops on a weak device or a low battery. */
async function watch() {
  watching = true;
  rest();
  const stop = () => { slow = true; document.querySelectorAll("#season, #auth > .season").forEach((place) => place.replaceChildren()); };
  const battery = await navigator.getBattery?.().catch(() => null);
  if (battery && !battery.charging && battery.level < 0.2) return stop();
  let late = 0;
  for (let i = 0; i < 4; i++) { // the first seconds after loading are busy anyway
    await new Promise((done) => setTimeout(done, 2500));
    if (document.hidden || ![...document.querySelectorAll(".season")].some((place) => place.offsetParent && place.firstChild)) continue;
    const from = performance.now();
    let frames = 0;
    await new Promise((done) => { const next = () => (++frames < 20 ? requestAnimationFrame(next) : done()); requestAnimationFrame(next); });
    if (!document.hidden && performance.now() - from > 800 && ++late === 2) return stop(); // under 25 a second
  }
}

// ---- a look from the user's own words ----

export function theme(card, body, ui) {
  const { el } = ui;
  const sky = el("div", { class: "season" });
  const view = el("div", { class: "look", "data-look": card.dark ? "dark" : "light" }, sky,
    el("div", { class: "look-side" }, el("b", {}, "Anu"), el("span", {}, "New chat"), el("span", {}, "Library")),
    el("div", { class: "look-main" },
      el("p", { class: "look-ask" }, "How was your day?"),
      el("p", {}, "Better now. ", el("span", {}, "This is how replies look.")),
      el("span", { class: "look-go" }, "Send")));
  paint(view, card.colours);
  fill(sky, card, 0.5);
  const used = () => localStorage.season === "mine" && ownLook()?.id === card.id;
  const use = el("button", { type: "button", class: "primary with-icon", onclick: () => {
    if (used()) {
      localStorage.season = body.before || "auto";
    } else {
      if (localStorage.season !== "mine") body.before = localStorage.season;
      localStorage.look = JSON.stringify(card);
      localStorage.season = "mine";
      slow = false; // asked for, so it may try again
      ui.toast("This is how Anu looks now. Settings > General changes it back.");
    }
    showLook();
    label();
  } });
  const label = () => use.replaceChildren(ui.icon(used() ? "redo" : "check"), used() ? "Go back to before" : "Use this look");
  label();
  body.append(view, el("div", { class: "row start" }, use,
    el("button", { type: "button", class: "secondary with-icon", onclick: () => ui.suggest(`Change the look "${card.title}": `) }, ui.icon("pen"), "Change it")));
}
