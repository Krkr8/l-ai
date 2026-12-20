/** Shows the place in a message that a search has led to. */
import { shared } from "../state/little";

export type Goal = { message: string; marks: string[] };

/** The message that was found last. If it is folded, it opens. */
export const opened = shared<string | null>(null);

const NAME = "found";
const SHOWN = 7000; // milliseconds
let timer: ReturnType<typeof setTimeout> | undefined;

function places(inside: HTMLElement, marks: string[]): Range[] {
  const found: Range[] = [];
  const words = [...marks].sort((a, b) => b.length - a.length);
  const walker = document.createTreeWalker(inside, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const text = node.nodeValue ?? "";
    for (const word of words)
      for (let at = text.indexOf(word); at >= 0 && word; at = text.indexOf(word, at + word.length)) {
        const range = new Range();
        range.setStart(node, at);
        range.setEnd(node, at + word.length);
        found.push(range);
      }
  }
  return found.sort((a, b) => a.compareBoundaryPoints(Range.START_TO_START, b));
}

export function showFound(scroller: HTMLElement, { message, marks }: Goal) {
  const article = scroller.querySelector<HTMLElement>(`[data-message="${message}"]`);
  const inside = article?.querySelector<HTMLElement>(".bubble, .writing") ?? article;
  if (!article || !inside) return;
  const ranges = places(article, marks);
  clearTimeout(timer);
  if ("highlights" in CSS) {
    CSS.highlights.set(NAME, new Highlight(...ranges));
    timer = setTimeout(() => CSS.highlights.delete(NAME), SHOWN);
  }
  const first = ranges[0]?.getBoundingClientRect();
  const box = scroller.getBoundingClientRect();
  if (first?.height && (first.top < box.top + 40 || first.bottom > box.bottom - 60))
    scroller.scrollTop += first.top - box.top - box.height / 3;
  inside.animate(
    [
      { boxShadow: "0 0 0 8px var(--flash)", backgroundColor: "var(--flash)" },
      { boxShadow: "0 0 0 8px transparent" },
    ],
    { duration: 1800, easing: "ease-out" },
  );
}
