// Desktop notifications, shown by the browser while Anu is open in a tab.

const supported = "Notification" in window;

export const notifying = () => supported && Notification.permission === "granted" && localStorage.notify !== "off";

/** Browsers only allow asking after a click or a key press. */
export async function askToNotify() {
  if (supported && Notification.permission === "default" && localStorage.notify !== "off") {
    await Notification.requestPermission();
  }
  return notifying();
}

export function notify(body, tag, onclick) {
  if (!notifying()) return;
  try {
    const note = new Notification("Anu", { body: body.slice(0, 180), icon: "/static/icon.svg", tag });
    note.onclick = () => { focus(); note.close(); onclick?.(); };
  } catch {
    // Some phone browsers only allow notifications from an installed app.
  }
}

/** For a reply that finished while the user was looking elsewhere. */
export function notifyReply(live, chatId, open) {
  if (live.stopping || (!document.hidden && document.hasFocus())) return;
  const text = (live.error || live.text).replace(/[#*`>_|]+/g, "").replace(/\s+/g, " ").trim();
  notify(text || "Your reply is ready.", `reply-${chatId}`, () => open(chatId));
}
