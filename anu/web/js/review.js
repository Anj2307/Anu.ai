// Daily review: flashcards come back just before they would be forgotten.

const count = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

/** Fills the badge in the sidebar, and says once a day that cards are ready. */
export async function checkReview({ $, api, notify, open, email }) {
  const { due } = await api("GET", "review").catch(() => ({ due: 0 }));
  $("review-count").textContent = due > 99 ? "99+" : String(due);
  $("review-count").hidden = !due;
  const key = `review:${email}`;
  const today = new Date().toDateString();
  if (due && localStorage.getItem(key) !== today) {
    localStorage.setItem(key, today);
    notify(`${count(due, "card")} ready for today's review.`, "review", open);
  }
}

export async function openReview({ el, api, guard, openDialog, refresh, when }) {
  const body = el("div", { class: "learn review" });
  openDialog("Daily review", body);
  let data = await api("GET", "review");
  let queue = data.cards;
  let done = 0;
  let flipped = false;

  const decks = () => data.decks.length ? el("details", {}, el("summary", {}, `Your decks (${count(data.total, "card")})`),
    el("div", { class: "list" }, data.decks.map((deck) => {
      const row = el("div", {}, el("span", { dir: "auto" }, `${deck.title} (${deck.cards})`),
        el("button", { type: "button", class: "secondary", onclick: guard(async (event) => {
          // A second press confirms, as this cannot be undone.
          const button = event.currentTarget;
          if (!button.dataset.sure) { button.dataset.sure = "1"; button.textContent = "Remove for good?"; return; }
          await api("POST", "review-remove", { title: deck.title });
          await reload();
        }) }, "Remove"));
      return row;
    }))) : null;

  async function reload() {
    data = await api("GET", "review");
    queue = data.cards;
    flipped = false;
    draw();
    refresh();
  }

  function draw() {
    if (!queue.length) {
      const text = !data.total ? "Nothing here yet. Make flashcards or a quiz with Learn, then press “Review daily”. Each card comes back just before you would forget it."
        : `Nothing left for now.${data.next_at ? ` The next card is ready ${when(data.next_at)}.` : ""}`;
      return body.replaceChildren(...[done ? el("p", { class: "score", role: "status" }, `${count(done, "card")} reviewed`) : null,
        el("p", { class: "muted" }, text), decks()].filter(Boolean));
    }
    const card = queue[0];
    const answer = (choice) => guard(async () => {
      await api("POST", `review/${card.id}`, { answer: choice });
      done++;
      flipped = false;
      queue = queue.slice(1);
      if (!queue.length) return reload(); // there may be more than one page
      draw();
      refresh();
    });
    const wait = (days) => (days <= 1 ? "tomorrow" : `in ${days} days`);
    const choices = [["again", "Forgot", "in 10 minutes"], ["good", "Knew it", wait(card.waits.good)], ["easy", "Easy", wait(card.waits.easy)]];
    body.replaceChildren(
      el("progress", { max: String(done + queue.length), value: String(done), "aria-label": `${done} done` }),
      el("p", { class: "muted", dir: "auto" }, `${card.deck}, ${queue.length} left`),
      el("button", { type: "button", class: `flash ${flipped ? "back" : ""}`, onclick: () => { flipped = !flipped; draw(); } },
        el("span", { dir: "auto", role: "status" }, flipped ? card.back : card.front),
        el("small", {}, flipped ? "Show the question" : "Show the answer")),
      flipped ? el("div", { class: "row answers" }, choices.map(([choice, label, back]) =>
        el("button", { type: "button", class: choice === "good" ? "primary" : "secondary", onclick: answer(choice) }, label, el("small", {}, back)))) : "",
      decks());
    body.querySelector(flipped ? ".primary" : ".flash").focus({ preventScroll: true });
  }
  draw();
}
