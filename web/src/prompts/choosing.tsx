/** Choosing a saved prompt in the message box: "/" at the very beginning, then a few letters of its name. */
import { Plus } from "lucide-react";
import { type KeyboardEvent, useEffect, useRef, useState } from "react";
import { prompting } from "../state/page";
import { useKnown } from "../state/store";
import type { Prompt } from "../state/types";
import { simple, t } from "../words";

const NEW = "new";
type Row = Prompt | typeof NEW;

/** Those that fit, best first: the name begins with it, has it somewhere, or the words are in the text. */
function fitting(all: Prompt[], asked: string): Prompt[] {
  const words = simple(asked).split(/\s+/).filter(Boolean);
  const rank = (one: Prompt) => {
    const name = simple(one.name);
    if (name.startsWith(words.join(" "))) return 0;
    if (words.every((word) => name.includes(word))) return 1;
    return words.every((word) => simple(`${one.name} ${one.text}`).includes(word)) ? 2 : 3;
  };
  return all
    .map((one) => ({ one, rank: rank(one) }))
    .filter((found) => found.rank < 3)
    .sort((a, b) => a.rank - b.rank)
    .map((found) => found.one);
}

/** [take] gets the chosen text in place of what is written. [quick]: there is no room for making a new one. */
export function useChoosing(text: string, take: (text: string) => void, quick: boolean) {
  const all = useKnown((known) => known.prompts);
  const asked = /^\/[^\n]*$/.test(text) ? text.slice(1) : null;
  const [at, setAt] = useState(0);
  const [away, setAway] = useState(false); // sent away with Escape, until another message begins
  const [before, setBefore] = useState(asked);
  if (before !== asked) {
    setBefore(asked);
    setAt(0);
    if (asked === null) setAway(false);
  }
  const rows: Row[] = asked === null || away ? [] : fitting(all, asked);
  // A path begins like that too. When nothing fits, Enter sends as always.
  if (asked === "" && !away && !quick) rows.push(NEW);
  const chosen = Math.min(at, rows.length - 1);
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => {
    list.current?.querySelector(`[data-index="${chosen}"]`)?.scrollIntoView({ block: "nearest" });
  }, [chosen]);

  const run = (row: Row | undefined) => {
    if (!row) return;
    if (row !== NEW) return take(row.text);
    take("");
    prompting.set({ id: null });
  };
  /** Whether a key was meant for the list. */
  const key = (event: KeyboardEvent): boolean => {
    if (!rows.length || event.nativeEvent.isComposing || event.shiftKey || event.ctrlKey || event.altKey)
      return false;
    if (event.key === "ArrowDown") setAt((chosen + 1) % rows.length);
    else if (event.key === "ArrowUp") setAt((chosen + rows.length - 1) % rows.length);
    else if (event.key === "Enter" || event.key === "Tab") run(rows[chosen]);
    else if (event.key === "Escape") setAway(true);
    else return false;
    event.preventDefault();
    event.stopPropagation(); // Escape would also stop a reply
    return true;
  };
  const shown = rows.length > 0 && (
    <div
      className="prompts"
      ref={list}
      role="listbox"
      id="prompts-found"
      aria-label={t("prompts.title")}
      tabIndex={-1}
      onPointerDown={(event) => event.preventDefault()} // the cursor stays in the message box
    >
      {rows.map((row, index) => (
        // biome-ignore lint/a11y/useKeyWithClickEvents lint/a11y/useFocusableInteractive: the message box has the keyboard
        <div
          key={row === NEW ? NEW : row.id}
          role="option"
          id={`prompt-${index}`}
          data-index={index}
          aria-selected={index === chosen}
          onPointerMove={() => index !== chosen && setAt(index)}
          onClick={() => run(row)}
        >
          {row === NEW ? (
            <>
              <Plus size={16} />
              <span className="two">
                <span className="one">{t("prompts.new")}</span>
                {!all.length && <small>{t("prompts.none")}</small>}
              </span>
            </>
          ) : (
            <span className="two">
              <span className="one" dir="auto">
                {row.name}
              </span>
              <small className="one" dir="auto">
                {row.text}
              </small>
            </span>
          )}
        </div>
      ))}
    </div>
  );
  return { key, shown, active: rows.length ? `prompt-${chosen}` : undefined };
}
