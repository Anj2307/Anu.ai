// Tokens used today and this week, refreshed while the panel is open.

const number = (n) => n.toLocaleString("en-IN");
const PURPOSES = { reply: "Replies", task: "Tracking", memory: "Saving to memory", title: "Chat titles", summary: "Summaries", check: "Second opinions" };

export function usagePanel({ el, api }) {
  const box = el("section", { class: "usage" }, el("p", { class: "muted" }, "Loading..."));

  const tile = (label, sum) =>
    el("div", { class: "tile" }, el("small", {}, label), el("b", {}, number(sum?.total ?? 0)),
      el("span", {}, `${number(sum?.input ?? 0)} sent, ${number(sum?.output ?? 0)} received`));

  const table = (title, rows, name) =>
    el("div", {}, el("h3", {}, title),
      el("table", {}, el("tbody", {}, rows.map((r) =>
        el("tr", {}, el("td", {}, name(r.name)), el("td", {}, `${number(r.requests)} call${r.requests === 1 ? "" : "s"}`), el("td", {}, `${number(r.total)} tokens`))))));

  function draw(data) {
    const most = Math.max(1, ...data.days.map((d) => d.total));
    const plan = data.plan;
    box.replaceChildren(
      plan ? el("div", { class: "plan" }, el("p", {}, el("b", {}, `${plan.name} plan`), ` ${number(plan.used)} of ${plan.limit ? number(plan.limit) : "unlimited"} tokens today`),
        plan.limit ? el("progress", { max: String(plan.limit), value: String(Math.min(plan.used, plan.limit)), "aria-label": "Used of today's tokens" }) : "") : "",
      el("div", { class: "tiles" }, tile("Today", data.today), tile("Last 7 days", data.week), tile("Last model call", data.last)),
      el("p", { class: "muted", "aria-live": "polite" },
        `Live: ${number(data.last_minute.total)} tokens in the last minute. Model calls today: ${number(data.today.requests)}. ${number(data.week.cached)} tokens reused from cache this week.`),
      el("div", { class: "bars", role: "img", "aria-label": data.days.map((d) => `${d.day}: ${d.total} tokens`).join(", ") },
        data.days.map((d) => {
          const bar = el("i", {});
          bar.style.height = `${Math.max(2, (d.total / most) * 100)}%`;
          return el("div", { title: `${d.day}: ${number(d.total)} tokens` }, el("span", {}, bar), el("small", {}, d.day));
        })),
      data.week.requests
        ? el("div", {}, table("What used them this week", data.by_purpose, (n) => PURPOSES[n] || n), table("Models", data.by_model, (n) => n))
        : el("p", { class: "muted" }, "Nothing used yet. Numbers appear after your next message."),
    );
  }

  async function refresh(first) {
    if (!first && !box.isConnected) return;
    if (first || box.offsetParent) {
      try {
        draw(await api("GET", "usage"));
      } catch (error) {
        box.replaceChildren(el("p", { class: "muted" }, error.message));
      }
    }
    setTimeout(refresh, 3000);
  }

  refresh(true);
  return box;
}
