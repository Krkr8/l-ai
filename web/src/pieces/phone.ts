/** What a web app on a phone needs and a window on a desktop has by itself. */

/**
 * Keeps the page as high as what can be seen of it. An iPhone lays its keyboard over the page and pushes the page up
 * behind it, so the message box would stand anywhere but above the keyboard.
 */
export function fitAboveKeyboard() {
  const seen = window.visualViewport;
  if (!seen) return;
  const page = document.documentElement;
  const { style, dataset } = page;
  const fit = () => {
    if (seen.scale > 1.01) return; // somebody looks at something more closely
    // Not `innerHeight`: while the keyboard opens, an iPhone gives the part that is seen there too.
    const covered = page.clientHeight - seen.height;
    const keyboard = covered > 100;
    if (keyboard) {
      style.setProperty("--seen", `${seen.height}px`);
      style.setProperty("--covered", `${covered}px`);
      dataset.keyboard = "";
    } else {
      style.removeProperty("--seen");
      style.removeProperty("--covered");
      delete dataset.keyboard;
    }
    if (scrollY || scrollX) scrollTo(0, 0);
  };
  seen.addEventListener("resize", fit);
  seen.addEventListener("scroll", fit);
}

const KEPT = ["--bg", "--text", "--soft", "--tone", "--on", "--line", "--card"];

/** The bar above a web app has the colour of the app. The page for a computer that is away gets the same colours. */
export function tellColours() {
  const look = getComputedStyle(document.documentElement);
  const colour = look.backgroundColor;
  for (const one of document.querySelectorAll('meta[name="theme-color"]'))
    one.setAttribute("content", colour);
  try {
    const kept = Object.fromEntries(KEPT.map((name) => [name, look.getPropertyValue(name).trim()]));
    const dark = matchMedia("(prefers-color-scheme: dark)").matches;
    localStorage.setItem(
      "look",
      JSON.stringify({
        dark,
        language: document.documentElement.lang,
        colours: { ...kept, "color-scheme": look.colorScheme },
      }),
    );
  } catch {
    // Without a place to keep them, that page has its usual colours.
  }
}

/** Shows something clear when the computer can't be reached. It keeps nothing of the chats. */
export function awayPage() {
  if (location.protocol === "https:") void navigator.serviceWorker?.register("/sw.js").catch(() => {});
}

/** Lets a finger push something that lies on top back to the side it came from. */
export function pushAway(element: HTMLElement, close: () => void): () => void {
  let from: { x: number; y: number; at: number } | undefined;
  let pushed = 0;
  let moving = false;
  const { style } = element;
  const began = (event: TouchEvent) => {
    const finger = event.touches[0];
    from =
      finger && event.touches.length === 1
        ? { x: finger.clientX, y: finger.clientY, at: event.timeStamp }
        : undefined;
    moving = false;
    pushed = 0;
  };
  const moved = (event: TouchEvent) => {
    const finger = event.touches[0];
    if (!from || !finger) return;
    const away = getComputedStyle(element).direction === "rtl" ? 1 : -1;
    const across = (finger.clientX - from.x) * away;
    const down = Math.abs(finger.clientY - from.y);
    if (!moving) {
      if (down > 10) from = undefined; // it scrolls
      moving = across > 10 && across > down;
    }
    if (!moving) return;
    pushed = Math.max(0, across);
    style.transition = "none";
    style.transform = `translateX(${pushed * away}px)`;
  };
  const ended = (event: TouchEvent) => {
    if (moving && from) {
      const quick = pushed / Math.max(1, event.timeStamp - from.at) > 0.4;
      if (pushed > element.offsetWidth / 3 || quick) close();
      // From here the usual movement takes over.
      style.transition = "";
      style.transform = "";
    }
    from = undefined;
    moving = false;
  };
  element.addEventListener("touchstart", began, { passive: true });
  element.addEventListener("touchmove", moved, { passive: true });
  element.addEventListener("touchend", ended);
  element.addEventListener("touchcancel", ended);
  return () => {
    element.removeEventListener("touchstart", began);
    element.removeEventListener("touchmove", moved);
    element.removeEventListener("touchend", ended);
    element.removeEventListener("touchcancel", ended);
  };
}
