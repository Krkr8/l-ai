// The page for when the computer with L-Ai can't be reached, on a phone and in a window to another computer.
const { style } = document.documentElement;
const again = document.getElementById("again");
const own = document.getElementById("own");
let asking = false;

const ARABIC = {
  title: "لا يمكن الوصول إلى حاسوبك",
  why: "يعمل L‑Ai على حاسوبك الآخر. قد يكون مطفأً أو في وضع السكون، أو أن L‑Ai لا يعمل هناك.",
  check: "تأكد أيضًا من اتصال الجهازين بالإنترنت، ومن اتصال Tailscale إن كنت تستخدمه.",
  again: "إعادة المحاولة",
  own: "استخدام L‑Ai الموجود على هذا الحاسوب",
  told: "سيفتح من تلقاء نفسه فور عودة الحاسوب.",
};
let language = navigator.language;

try {
  const { dark, colours, language: chosen } = JSON.parse(localStorage.getItem("look"));
  language = chosen ?? language;
  // The phone may have become dark since then.
  if (dark === matchMedia("(prefers-color-scheme: dark)").matches || colours["color-scheme"] !== "light dark")
    for (const [name, value] of Object.entries(colours)) style.setProperty(name, value);
} catch {
  // The usual colours, then.
}
if (language.startsWith("ar")) {
  document.documentElement.lang = "ar";
  document.documentElement.dir = "rtl";
  for (const [id, text] of Object.entries(ARABIC)) document.getElementById(id).textContent = text;
}

async function look() {
  if (asking) return;
  asking = true;
  try {
    const answer = await fetch("/api/state", { cache: "no-store", signal: AbortSignal.timeout(8000) });
    if (answer.ok) return location.reload();
  } catch {
    // Still away.
  } finally {
    asking = false;
    again.disabled = false;
  }
}

again.addEventListener("click", () => {
  again.disabled = true;
  void look();
});
// Only the app on a laptop has an L-Ai of its own to go back to.
own.hidden = location.hostname !== "127.0.0.1";
own.addEventListener("click", async () => {
  own.disabled = true;
  try {
    const answer = await fetch("/api/window", { method: "POST", body: '{"to":null}' });
    if (answer.ok) return location.reload();
  } catch {
    // The app itself is gone; there is nothing to go back to.
  }
  own.disabled = false;
});

setInterval(look, 5000);
document.addEventListener("visibilitychange", () => document.visibilityState === "visible" && look());
