/**
 * Keeps the end of a conversation in view while it grows, until the person scrolls up.
 *
 * Nothing here reads the layout while text arrives except one height per frame.
 */
import { type RefObject, useCallback, useEffect, useRef, useState } from "react";

const NEAR = 48; // pixels from the end that count as "at the end"
const GLIDE = 0.09; // seconds in which two thirds of the way are done

const SETTLED = 250; // milliseconds after a change of the content in which the browser may still move the view
const UPWARDS = new Set(["ArrowUp", "PageUp", "Home"]);

const calm = matchMedia("(prefers-reduced-motion: reduce)");

/** Where a chat was scrolled to when it was left: a message, and how far its top was from the top of the window. */
export const left = new Map<string, { message: string; top: number }>();

export const open = new Map<string, () => void>();

/** Shows the end of a chat, now or when it is opened next, wherever it was left. */
export function showEnd(chat: string) {
  left.delete(chat);
  open.get(chat)?.();
}

export function useFollow(scroller: RefObject<HTMLElement | null>, content: RefObject<HTMLElement | null>) {
  const following = useRef(true);
  const frame = useRef(0);
  const before = useRef(0);
  const place = useRef(0);
  const [away, setAway] = useState(false);

  const glide = useCallback(() => {
    if (frame.current) return;
    before.current = performance.now();
    const step = (now: number) => {
      frame.current = 0;
      const box = scroller.current;
      if (!box || !following.current) return;
      const end = box.scrollHeight - box.clientHeight;
      const from = box.scrollTop;
      const gap = end - from;
      if (gap < 1) return;
      const seconds = Math.min(0.1, (now - before.current) / 1000);
      before.current = now;
      // At least one pixel, because browsers round.
      const move = calm.matches || gap > 3000 ? gap : Math.max(1, gap * (1 - Math.exp(-seconds / GLIDE)));
      box.scrollTop = place.current = Math.min(end, from + move);
      frame.current = requestAnimationFrame(step);
    };
    frame.current = requestAnimationFrame(step);
  }, [scroller]);

  /** Goes to the end: at once when a chat is opened, gliding when the person asked for it. */
  const toEnd = useCallback(
    (atOnce = false) => {
      following.current = true;
      setAway(false);
      const box = scroller.current;
      if (atOnce && box) box.scrollTop = place.current = box.scrollHeight;
      else glide();
    },
    [scroller, glide],
  );

  const leave = useCallback(() => {
    following.current = false;
  }, []);

  useEffect(() => {
    const box = scroller.current;
    const inside = content.current;
    if (!box || !inside) return;
    const gap = () => box.scrollHeight - box.clientHeight - box.scrollTop;
    const up = (event: WheelEvent) => {
      if (event.deltaY < 0 && box.scrollHeight > box.clientHeight) following.current = false;
    };
    let touched = 0;
    const touch = (event: TouchEvent) => {
      const y = event.touches[0]?.clientY ?? 0;
      if (event.type === "touchmove" && y > touched + 2) following.current = false;
      touched = y;
    };
    let held = false; // the scroll bar
    let key = Number.NEGATIVE_INFINITY;
    const press = (event: PointerEvent) => {
      held = event.target === box;
    };
    const release = () => {
      held = false;
    };
    const typed = (event: KeyboardEvent) => {
      if (event.key === "Tab") key = performance.now(); // may go to something further up
      const at = event.target as HTMLElement;
      const ours = at === document.body || (box.contains(at) && !at.closest("input, textarea, [role^=menu]"));
      if (!ours || event.defaultPrevented || box.scrollHeight <= box.clientHeight) return;
      // Let go before the view moves, or the gliding would hold it back.
      if (UPWARDS.has(event.key) || (event.key === " " && event.shiftKey)) following.current = false;
    };
    let tall = box.scrollHeight;
    let changed = Number.NEGATIVE_INFINITY;
    /** When something gets shorter, the browser moves the view up. That isn't the person scrolling. */
    const byItself = () => {
      const now = performance.now();
      return !held && now - key > 1000 && (box.scrollHeight !== tall || now - changed < SETTLED);
    };
    const scrolled = () => {
      // Scroll bars and keys say nothing in advance, so any move up that nothing else explains counts.
      if (following.current && box.scrollTop < place.current - 2 && gap() > 2) {
        if (byItself()) glide();
        else following.current = false;
      }
      place.current = box.scrollTop;
      if (!following.current && gap() < 4) following.current = true;
      setAway(!following.current && gap() > NEAR);
    };
    let high = box.clientHeight;
    let taken: ReturnType<typeof setTimeout> | undefined;
    const watcher = new ResizeObserver(() => {
      const less = high - box.clientHeight;
      high = box.clientHeight;
      const { moving } = document.documentElement.dataset;
      if (less && moving) {
        // The text goes up and down together with the message box below it. When a finger moves it just now, that
        // counts, until the end of the text would come loose from the box: from there on the box takes it along.
        if (moving === "scrolling" && gap() < 0) {
          clearTimeout(taken);
          box.style.overflow = "hidden"; // or the finger pulls it back in every other picture
          taken = setTimeout(() => box.style.removeProperty("overflow"), 450);
        }
        if (moving !== "scrolling" || box.style.overflow)
          box.scrollTop = following.current || box.style.overflow ? box.scrollHeight : box.scrollTop + less;
        place.current = box.scrollTop;
        return;
      }
      if (box.scrollHeight < tall) place.current = Math.min(place.current, box.scrollTop);
      if (box.scrollHeight !== tall) changed = performance.now();
      tall = box.scrollHeight;
      if (following.current) glide();
      else setAway(gap() > NEAR);
    });
    watcher.observe(inside);
    watcher.observe(box);
    box.addEventListener("wheel", up, { passive: true });
    box.addEventListener("touchstart", touch, { passive: true });
    box.addEventListener("touchmove", touch, { passive: true });
    box.addEventListener("pointerdown", press, { passive: true });
    addEventListener("pointerup", release, { passive: true });
    addEventListener("keydown", typed, { passive: true });
    box.addEventListener("leafing-up", leave);
    box.addEventListener("scroll", scrolled, { passive: true });
    return () => {
      watcher.disconnect();
      cancelAnimationFrame(frame.current);
      frame.current = 0;
      box.removeEventListener("wheel", up);
      box.removeEventListener("touchstart", touch);
      box.removeEventListener("touchmove", touch);
      box.removeEventListener("pointerdown", press);
      removeEventListener("pointerup", release);
      removeEventListener("keydown", typed);
      box.removeEventListener("leafing-up", leave);
      box.removeEventListener("scroll", scrolled);
    };
  }, [scroller, content, glide, leave]);

  return { away, toEnd, leave, following };
}
