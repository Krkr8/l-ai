import { ChevronDown } from "lucide-react";
import { useId, useState } from "react";
import { Markdown } from "../markdown/Markdown";
import type { Part } from "../state/types";
import { t, type Word } from "../words";

/** What happened between two pieces of text, in one line that can be unfolded. Its height never changes by itself. */
export function Steps({ parts, busy }: { parts: Part[]; busy: boolean }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const last = parts.at(-1);
  if (!last) return null;
  const running = busy && (last.kind === "thought" || last.data?.state === "busy");
  const told = parts.filter((part) => part.kind === "step");
  const name =
    running || parts.length === 1
      ? label(last, running)
      : told.length === 1 && told[0]
        ? label(told[0], false)
        : told.length > 1
          ? t("step.many", { count: told.length })
          : label(last, false);
  const more = parts.some((part) => part.kind === "thought" && part.text) || parts.length > 1;
  return (
    <div className="steps" data-busy={running || undefined}>
      {more ? (
        <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} aria-controls={id}>
          <span key={name}>{name}</span>
          <ChevronDown size={15} />
        </button>
      ) : (
        <p>
          <span key={name}>{name}</span>
        </p>
      )}
      {open && (
        <div id={id} className="unfolded">
          {parts.map((part) =>
            part.kind === "thought" ? (
              <Markdown key={part.id} text={part.text} arriving={false} />
            ) : (
              <p key={part.id}>{label(part, busy && part === last)}</p>
            ),
          )}
        </div>
      )}
    </div>
  );
}

const DONE: Record<string, Word> = {
  summing_up: "step.summed_up",
  fetching_program: "step.fetched_program",
  starting_model: "step.started_model",
  checking: "step.checked",
  wording: "step.worded",
};
const BUSY: Record<string, Word> = {
  summing_up: "step.summing_up",
  fetching_program: "step.fetching_program",
  starting_model: "step.starting_model",
  checking: "step.checking",
  wording: "step.wording",
};

function label(part: Part, running: boolean): string {
  if (part.kind === "thought") return t(running ? "step.thinking" : "step.thought");
  const what = part.data?.what ?? "";
  const word = (running ? BUSY : DONE)[what];
  return word ? t(word) : what;
}
