// The admin board. Everything is written with textContent, so no data can run.

const el = (tag, props = {}, ...children) => {
  const node = document.createElement(tag);
  Object.entries(props).forEach(([key, value]) => node.setAttribute(key, value));
  node.append(...children.flat().filter((c) => c !== null && c !== undefined));
  return node;
};
const number = (n) => Number(n || 0).toLocaleString("en-IN");
const when = (s) => (s ? new Date(s * 1000).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }) : "never");
const size = (b) => (b > 1e9 ? `${(b / 1e9).toFixed(1)} GB` : b > 1e6 ? `${(b / 1e6).toFixed(1)} MB` : `${Math.round(b / 1e3)} KB`);
const lasted = (s) => (s > 86400 ? `${Math.floor(s / 86400)} d` : s > 3600 ? `${Math.floor(s / 3600)} h` : `${Math.floor(s / 60)} min`);

const tile = (label, value, note) => el("div", { class: "tile" }, el("small", {}, label), el("b", {}, value), el("span", {}, note || ""));
const panel = (cls, title, ...content) => el("section", { class: cls }, el("h2", {}, title), ...content);
const table = (heads, rows, empty = "Nothing yet.") =>
  rows.length
    ? el("div", { class: "scroll" }, el("table", {}, el("thead", {}, el("tr", {}, heads.map((h) => el("th", {}, h)))),
        el("tbody", {}, rows.map((r) => el("tr", {}, r.map((c) => el("td", {}, c)))))))
    : el("p", { class: "muted" }, empty);

function bars(days, key) {
  const most = Math.max(1, ...days.map((d) => d[key]));
  return el("div", { class: "bars" }, days.map((d) => {
    const bar = el("i");
    bar.style.height = `${Math.max(2, (d[key] / most) * 100)}%`;
    return el("div", { title: `${d.day}: ${number(d[key])}` }, el("span", {}, bar), el("small", {}, d.day));
  }));
}

async function change(person, values) {
  const reply = await fetch(`/api/admin/users/${person.id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(values) });
  if (!reply.ok) document.getElementById("updated").textContent = (await reply.json().catch(() => ({}))).detail || "That did not work.";
  document.activeElement?.blur();
  await load();
}

function planOf(person, plans) {
  const pick = el("select", { "aria-label": `Plan of ${person.email}` }, plans.map((p) => el("option", { value: p.name }, p.name)));
  pick.value = person.plan;
  pick.addEventListener("change", () => change(person, { plan: pick.value }));
  const limit = plans.find((p) => p.name === person.plan)?.tokens;
  return el("div", { class: "plan" }, pick, el("small", { class: limit && person.today >= limit ? "bad" : "muted" }, `${number(person.today)} of ${limit ? number(limit) : "unlimited"} today`));
}

function access(person) {
  if (person.you) return "You";
  const button = el("button", { type: "button", class: "secondary" }, person.suspended ? "Restore" : "Suspend");
  button.addEventListener("click", () => {
    // A second press confirms, as this signs the person out at once.
    if (!person.suspended && !button.dataset.sure) { button.dataset.sure = "1"; button.textContent = "Sure?"; return; }
    change(person, { suspended: !person.suspended });
  });
  return button;
}

function draw(data) {
  const { totals: t, health: h, usage: u } = data;
  const lookups = h.cache_hits + h.cache_misses;
  document.getElementById("board").replaceChildren(
    el("div", { class: "tiles" },
      tile("People", number(t.users), `${number(t.signed_in)} sessions signed in`),
      tile("Chats", number(t.chats), `${number(t.messages)} messages`),
      tile("Tokens today", number(u.today.total), `${number(u.today.requests)} model calls`),
      tile("Tokens, 14 days", number(u.period.total), `${number(u.period.cached)} from cache`),
      tile("Files", number(t.files), size(t.file_bytes)),
      tile("Now", `${h.running} running`, `${h.waiting} waiting, up ${lasted(h.up_seconds)}`),
      tile("Cache hits", lookups ? `${Math.round((h.cache_hits / lookups) * 100)}%` : "-", `${number(lookups)} lookups`),
      tile("Ratings", `${data.feedback.up} up, ${data.feedback.down} down`, "last 14 days")),
    panel("wide", "Tokens a day", bars(data.days, "tokens")),
    panel("half", "Replies a day", bars(data.days, "replies")),
    panel("half", "Services",
      el("div", {}, Object.entries(data.services).map(([name, on]) => el("span", { class: `pill ${on ? "on" : "off"}` }, `${name}: ${on ? "on" : "off"}`))),
      el("p", { class: "muted" }, `Tracking tasks: ${Object.entries(data.tasks).map(([k, v]) => `${v} ${k}`).join(", ") || "none"}. Users' own keys: ${Object.entries(data.keys).map(([k, v]) => `${v} ${k}`).join(", ") || "none"}.`)),
    panel("wide", "People", table(
      ["Email", "Joined", "Last chat", "Messages sent", "Tokens, 14 days", ...(data.plans.length ? ["Plan"] : []), "Access"],
      data.users.map((p) => [p.email, when(p.joined), when(p.last_active), number(p.messages), number(p.tokens), ...(data.plans.length ? [planOf(p, data.plans)] : []), access(p)])),
    data.plans.length ? null : el("p", { class: "muted" }, "Nobody has a limit. To give people a daily token allowance, set ANU_PLANS in .env, for example Free:50000,Plus:300000,Pro:0.")),
    panel("half", "Models", table(["Model", "Calls", "Tokens"], u.by_model.map((m) => [m.name, number(m.requests), number(m.total)]))),
    panel("half", "What tokens went on", table(["Purpose", "Calls", "Tokens"], u.by_purpose.map((m) => [m.name, number(m.requests), number(m.total)]))),
    panel("half", "Tools used", table(["Tool", "Times"], data.tools.map((x) => [x.name, number(x.count)]))),
    panel("half", "Replies that failed", table(["When", "What the user was told"], data.errors.map((e) => [when(e.at), e.text]), "No failures in the last 14 days.")),
    panel("wide", "Server warnings since the last start", table(["When", "Where", "Warning"],
      data.warnings.map((w) => [when(w.at), w.where, el("span", { class: w.level === "ERROR" ? "bad" : "" }, w.text)]), "No warnings.")),
    panel("wide", "Account activity", table(["When", "Who", "What", "From"],
      data.events.map((e) => [when(e.at), e.who, e.action.replaceAll("_", " "), e.ip]))),
  );
}

const board = document.getElementById("board");
let closed = false;

async function load() {
  const reply = await fetch("/api/admin/overview");
  if (reply.status === 401 || reply.status === 404) {
    closed = true;
    board.replaceChildren(el("p", {}, "This page is only for the owner of this Anu. Sign in with that account, then open it again."));
    return;
  }
  if (!reply.ok) throw new Error();
  draw(await reply.json());
  document.getElementById("updated").textContent = `Updated ${new Date().toLocaleTimeString()}`;
}

async function refresh() {
  try {
    // Not while someone is choosing a plan or confirming.
    if (!document.hidden && !document.activeElement?.closest?.("#board select, #board button")) await load();
  } catch {
    document.getElementById("updated").textContent = "Cannot reach Anu. Trying again.";
  }
  if (!closed) setTimeout(refresh, 10_000);
}
refresh();
