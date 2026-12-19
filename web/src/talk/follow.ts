/**
 * Keeps the end of a conversation in view while it grows, until the person scrolls up.
 *
 * Nothing here reads the layout while text arrives except one height per frame.
 */
import { type RefObject, useCallback, useEffect, useRef, useState } from "react";

const NEAR = 48; // pixels from the end that count as "at the end"
const GLIDE = 0.09; // seconds in which two thirds of the way are done

const calm = matchMedia("(prefers-reduced-motion: reduce)");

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
    const scrolled = () => {
      // Scroll bars and keys say nothing in advance, so any move up that isn't ours counts.
      if (following.current && box.scrollTop < place.current - 2 && gap() > 2) following.current = false;
      place.current = box.scrollTop;
      if (!following.current && gap() < 4) following.current = true;
      setAway(!following.current && gap() > NEAR);
    };
    const watcher = new ResizeObserver(() => {
      if (following.current) glide();
      else setAway(gap() > NEAR);
    });
    watcher.observe(inside);
    watcher.observe(box);
    box.addEventListener("wheel", up, { passive: true });
    box.addEventListener("touchstart", touch, { passive: true });
    box.addEventListener("touchmove", touch, { passive: true });
    box.addEventListener("scroll", scrolled, { passive: true });
    return () => {
      watcher.disconnect();
      cancelAnimationFrame(frame.current);
      frame.current = 0;
      box.removeEventListener("wheel", up);
      box.removeEventListener("touchstart", touch);
      box.removeEventListener("touchmove", touch);
      box.removeEventListener("scroll", scrolled);
    };
  }, [scroller, content, glide]);

  return { away, toEnd, leave, following };
}
