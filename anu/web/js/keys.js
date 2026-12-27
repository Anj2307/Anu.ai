// The user's own model keys: connect one, pick its model, or remove it.

export function modelsPanel({ el, api, toast }, changed) {
  const box = el("section", {}, el("p", { class: "muted" }, "Loading..."));

  const act = (fn) => async (event) => {
    event?.preventDefault();
    try {
      await fn(event);
    } catch (error) {
      toast(error.message);
    }
    await draw();
  };

  function card(p) {
    const head = el("div", { class: "provider-head" }, el("b", {}, p.label),
      p.hint ? el("span", { class: "connected" }, `Connected, key ends ${p.hint}`)
        : el("a", { href: p.keys_page, target: "_blank", rel: "noopener noreferrer" }, "Get a key"));
    if (p.hint) {
      const menu = el("select", { "aria-label": `${p.label} model` }, p.models.map((m) => el("option", { value: m }, m)));
      menu.value = p.model;
      menu.addEventListener("change", act(async () => {
        await changed((await api("PATCH", `keys/${p.provider}`, { model: menu.value })).model);
      }));
      return el("div", { class: "provider" }, head, el("div", { class: "inline" }, menu,
        el("button", { type: "button", class: "secondary danger", onclick: act(async () => { await api("DELETE", `keys/${p.provider}`); await changed(""); }) }, "Remove")));
    }
    const input = el("input", { type: "password", required: true, minlength: "10", maxlength: "300", autocomplete: "off", placeholder: "Paste your API key", "aria-label": `${p.label} API key` });
    const connect = el("button", { class: "secondary" }, "Connect");
    return el("div", { class: "provider" }, head, el("form", { class: "inline", onsubmit: act(async () => {
      connect.disabled = true;
      connect.textContent = "Checking...";
      const saved = await api("PUT", `keys/${p.provider}`, { key: input.value });
      await changed(saved.model);
      toast(`${p.label} is connected`);
    }) }, input, connect));
  }

  async function draw() {
    try {
      const providers = await api("GET", "keys");
      box.replaceChildren(
        el("p", { class: "muted" }, "Use your own key to pick other models. Chats with your model go to that company and are billed to your account. Keys are stored encrypted and never shown again."),
        ...providers.map(card));
    } catch (error) {
      box.replaceChildren(el("p", { class: "muted" }, error.message));
    }
  }

  draw();
  return box;
}
