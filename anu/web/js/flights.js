// The flights card: pick one, type who is travelling, and confirm. Test bookings only.

const when = (text) =>
  new Date(text).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

// Rupees first. The airline charges in its own currency, so that is shown too.
const inr = (n) => new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 }).format(n);
const short = (o) => (o.rupees === null ? `${o.amount} ${o.currency}` : inr(o.rupees));
const charged = (o) => (o.rupees === null || o.currency === "INR" ? null : `charged as ${o.amount} ${o.currency}`);

export function flightsCard(card, { el, api, toast }) {
  const box = el("section", { class: "learn flights" }, el("p", { class: "muted" }, "Loading flights..."));
  let shown = null; // the offer whose form is open

  async function load() {
    try {
      draw((await api("GET", `flights/${card.search}`)).offers);
    } catch (error) {
      box.replaceChildren(el("p", { class: "muted" }, error.message));
    }
  }

  function draw(offers) {
    const done = offers.find((o) => o.status !== "offered");
    box.replaceChildren(
      el("h3", {}, "Flights"),
      el("p", { class: "muted" }, "Test mode: no real ticket is issued and no money is taken. Rupee prices use today's exchange rate."),
      ...offers.map((o) => row(o, done, offers)),
    );
  }

  function row(o, done, offers) {
    const stops = o.stops ? `${o.stops} stop${o.stops > 1 ? "s" : ""}` : "non-stop";
    const node = el("div", { class: "flight" },
      el("div", {},
        el("b", {}, o.airline),
        el("span", {}, `${o.from} ${when(o.departs)} to ${o.to} ${when(o.arrives)}, ${stops}`)),
      el("div", { class: "fare" }, el("b", {}, short(o)), el("span", {}, charged(o))));
    if (o.status === "booked") node.append(el("p", { class: "booked" }, `Test booking made. Reference ${o.reference}`));
    else if (o.status === "booking") node.append(el("p", { class: "muted" }, "Booking..."));
    else if (o.status === "unknown") node.append(el("p", { class: "problem" }, "Not clear whether this was booked. Check your Duffel dashboard."));
    else if (!done && shown === o.id) node.append(form(o));
    else if (!done) node.append(el("button", { type: "button", onclick: () => { shown = o.id; draw(offers); } }, "Select"));
    return node;
  }

  function form(o) {
    const field = (name, label, props = {}) => el("label", {}, label, el("input", { name, required: true, ...props }));
    const choice = (name, label, values) =>
      el("label", {}, label, el("select", { name }, values.map(([value, text]) => el("option", { value }, text))));
    const people = Array.from({ length: o.passengers }, (_, i) =>
      el("fieldset", {},
        el("legend", {}, `Passenger ${i + 1}`),
        choice("title", "Title", [["mr", "Mr"], ["ms", "Ms"], ["mrs", "Mrs"], ["miss", "Miss"], ["dr", "Dr"]]),
        field("given_name", "First name", { maxlength: "40" }),
        field("family_name", "Last name", { maxlength: "40" }),
        choice("gender", "Gender, as on the ID", [["f", "Female"], ["m", "Male"]]),
        field("born_on", "Date of birth", { type: "date" }),
        field("email", "Email", { type: "email" }),
        field("phone_number", "Phone with country code", { type: "tel", placeholder: "+919876543210", pattern: "\\+[1-9][0-9]{7,14}" })));
    const confirm = el("button", { type: "submit", class: "primary" }, `Confirm test booking: ${short(o)}`);
    return el("form", {
      onsubmit: async (event) => {
        event.preventDefault();
        confirm.disabled = true;
        const passengers = people.map((set) =>
          Object.fromEntries([...set.querySelectorAll("input, select")].map((i) => [i.name, i.value.trim()])));
        try {
          await api("POST", `flights/offers/${o.id}/book`, { passengers, amount: o.amount, currency: o.currency });
          shown = null;
        } catch (error) {
          toast(error.message);
        }
        // Redrawn either way: the price or the state may have changed.
        if (!shown) return load();
        const fresh = (await api("GET", `flights/${card.search}`).catch(() => null))?.offers.find((x) => x.id === o.id);
        if (!fresh || fresh.status !== "offered" || fresh.amount !== o.amount) return load();
        confirm.disabled = false; // keeps what was typed
      },
    }, people, confirm);
  }

  load();
  return box;
}
