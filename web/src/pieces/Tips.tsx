import { useEffect, useLayoutEffect, useRef, useState } from "react";

const AFTER = 550; // ms that the pointer has to rest
const FOLLOWING = 300; // ms in which the next one comes at once

type Tip = { text: string; at: DOMRect };

/** Says what a button without words does: the text in its `data-tip`, for the pointer and for the keyboard. */
export function Tips() {
  const [tip, setTip] = useState<Tip | null>(null);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let over: Element | null = null;
    let left = 0;
    const show = (element: HTMLElement) => {
      if (element.isConnected)
        setTip({ text: element.dataset.tip ?? "", at: element.getBoundingClientRect() });
    };
    const hide = () => {
      clearTimeout(timer);
      over = null;
      setTip((before) => {
        if (before) left = Date.now();
        return null;
      });
    };
    const moved = (event: PointerEvent) => {
      if (event.pointerType === "touch") return;
      const found = event.target instanceof Element ? event.target.closest<HTMLElement>("[data-tip]") : null;
      if (found === over) return;
      hide();
      over = found;
      if (found) timer = setTimeout(() => show(found), Date.now() - left < FOLLOWING ? 0 : AFTER);
    };
    const focused = (event: FocusEvent) => {
      const found = event.target instanceof HTMLElement && event.target.matches("[data-tip]:focus-visible");
      hide();
      if (found) timer = setTimeout(() => show(event.target as HTMLElement), AFTER);
    };
    const still = { capture: true, passive: true };
    document.addEventListener("pointerover", moved);
    document.addEventListener("focusin", focused);
    document.documentElement.addEventListener("pointerleave", hide);
    for (const what of ["pointerdown", "keydown", "scroll", "focusout"]) addEventListener(what, hide, still);
    return () => {
      hide();
      document.removeEventListener("pointerover", moved);
      document.removeEventListener("focusin", focused);
      document.documentElement.removeEventListener("pointerleave", hide);
      for (const what of ["pointerdown", "keydown", "scroll", "focusout"])
        removeEventListener(what, hide, still);
    };
  }, []);
  useLayoutEffect(() => {
    if (!tip || !box.current) return;
    const { offsetWidth: width, offsetHeight: height, style } = box.current;
    const middle = tip.at.left + tip.at.width / 2 - width / 2;
    const below = tip.at.bottom + 7;
    style.left = `${Math.round(Math.max(8, Math.min(middle, innerWidth - width - 8)))}px`;
    style.top = `${Math.round(below + height + 8 > innerHeight ? tip.at.top - height - 7 : below)}px`;
  }, [tip]);
  if (!tip?.text) return null;
  return (
    <div ref={box} className="tip" aria-hidden="true" dir="auto">
      {tip.text}
    </div>
  );
}
