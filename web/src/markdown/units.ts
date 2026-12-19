/**
 * Cuts arriving Markdown into pieces that can be shown one after the other without anything changing its
 * look later: a word, a whole formula, a link with its address, a line of a table.
 */

const LINE_START = /^[ \t]*(?:(?:[-*+]|\d{1,9}[.)]|#{1,6}|>)[ \t]+)+(?:\[[ xX]\][ \t]+)?/;
const MAYBE_LINE_START =
  /^[ \t]*(?:(?:[-*+]|\d{1,9}[.)]|#{1,6}|>)[ \t]+)*(?:[-*+>]|\d{1,9}[.)]?|#{1,6}|\[[ xX]?\]?)?[ \t]*$/;
const MAYBE_RULE = /^[ \t]*(?:-[- \t]*|\*[* \t]*|_[_ \t]*)$/;
const MAYBE_FENCE = /^[ \t]*(?:`{1,2}|~{1,2})$/;
const FENCE = /^[ \t]*(?:>[ \t]*|[-*+][ \t]+|\d{1,9}[.)][ \t]+)*(`{3,}|~{3,})/;
const DIVIDER = /^[ \t]*\|?[-:| \t]*$/;
// Scripts that are written without spaces.
const UNSPACED = /[\u0e00-\u0eff\u1780-\u17ff\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]/;
const LONGEST_WORD = 60;

/** An end that isn't there yet. */
const WAIT = -1;
const NONE = -2;

export class Units {
  at: number;
  private fence = "";
  private table = false;

  constructor(text = "", at = 0) {
    this.at = 0;
    if (at > 0) {
      for (const line of text.slice(0, at).split("\n")) this.pass(line);
      this.at = at;
    }
  }

  private pass(line: string) {
    const fence = FENCE.exec(line)?.[1];
    if (this.fence) {
      if (line.trim().startsWith(this.fence) && !line.trim().replaceAll(this.fence.charAt(0), ""))
        this.fence = "";
    } else if (fence) this.fence = fence;
    this.table = !this.fence && line.trimStart().startsWith("|");
  }

  /** Moves past the next piece. Says no when the rest of it has to arrive first; [all] means nothing will. */
  next(text: string, all: boolean): boolean {
    let at = this.at;
    let start = at === 0 || text[at - 1] === "\n";
    while (text[at] === "\n" || /^[ \t]*\n/.test(text.slice(at, at + 40))) {
      at = text.indexOf("\n", at) + 1;
      start = true;
      if (!this.fence) this.table = false;
    }
    if (at >= text.length) {
      if (all) this.at = text.length;
      return false;
    }
    if (start) {
      // A blank line above ends a table, a single line break doesn't.
      const above = text.slice(0, at).trimEnd();
      this.table =
        !this.fence &&
        at - above.length === 1 &&
        above
          .slice(above.lastIndexOf("\n") + 1)
          .trimStart()
          .startsWith("|");
      const whole = this.line(text, at, all);
      if (whole === WAIT) return false;
      if (whole !== NONE) {
        this.at = whole;
        return true;
      }
    }
    const end = this.fence ? this.plain(text, at, all) : this.word(text, at, start, all);
    if (end === WAIT) return false;
    this.at = end;
    return true;
  }

  /** Things that only make sense as whole lines. */
  private line(text: string, at: number, all: boolean): number {
    const found = text.indexOf("\n", at);
    const complete = found >= 0 || all;
    const end = found < 0 ? text.length : found;
    const line = text.slice(at, end);
    if (this.fence) {
      const trimmed = line.trim();
      const closing = trimmed !== "" && !trimmed.replaceAll(this.fence.charAt(0), "");
      if (!closing) return NONE;
      if (!complete) return WAIT;
      this.pass(line);
      return end;
    }
    if (FENCE.test(line)) {
      if (!complete) return WAIT;
      this.pass(line);
      return end;
    }
    if (!complete && (MAYBE_FENCE.test(line) || MAYBE_RULE.test(line))) return WAIT;
    if (MAYBE_RULE.test(line)) return end;
    if (!line.trimStart().startsWith("|")) return NONE;
    if (!complete) return WAIT;
    if (this.table || found < 0) return end;
    // The first line of a table only becomes one through the second, and the third decides the widths.
    const second = text.indexOf("\n", end + 1);
    const divider = text.slice(end + 1, second < 0 ? undefined : second);
    if (!DIVIDER.test(divider)) return end;
    if (second < 0) return all ? text.length : WAIT;
    const third = text.indexOf("\n", second + 1);
    const row = text.slice(second + 1, third < 0 ? undefined : third);
    if (row.trim() && !row.trimStart().startsWith("|")) return second;
    if (third < 0) return all ? text.length : WAIT;
    return row.trim() ? third : second;
  }

  private plain(text: string, at: number, all: boolean): number {
    const word = /[^\S\n]*[^\s]*/y;
    word.lastIndex = at;
    const end = at + (word.exec(text)?.[0].length ?? 0);
    return end < text.length || all || end - at > LONGEST_WORD ? Math.max(end, at + 1) : WAIT;
  }

  private word(text: string, from: number, start: boolean, all: boolean): number {
    let at = from;
    if (start) {
      const rest = text.slice(at, at + 80);
      if (!all && at + rest.length === text.length && MAYBE_LINE_START.test(rest)) return WAIT;
      at += LINE_START.exec(rest)?.[0].length ?? 0;
    }
    while (text[at] === " " || text[at] === "\t") at++;
    const word = at;
    while (at < text.length) {
      const letter = text.charAt(at);
      if (/\s/.test(letter)) return at;
      if (UNSPACED.test(letter)) return at + 1;
      const past = all ? this.atom(text, at, true) : this.atom(text, at, false);
      if (past === WAIT) return WAIT;
      at = past === NONE ? at + 1 : past;
      if (at - word > LONGEST_WORD && past === NONE) return at;
    }
    return all ? at : WAIT;
  }

  /** The end of something that has to be shown as a whole and starts at [at]. */
  private atom(text: string, at: number, all: boolean): number {
    const until = (close: string, from: number, most: number, sameLine = false): number => {
      const end = text.indexOf(close, from);
      const line = sameLine ? text.indexOf("\n", from) : -1;
      if (end >= 0 && end - at <= most && (line < 0 || end < line)) return end + close.length;
      if (all || text.length - at > most || line >= 0 || end >= 0) return NONE;
      return WAIT;
    };
    switch (text[at]) {
      case "\\": {
        const open = text[at + 1];
        if (open === undefined) return all ? NONE : WAIT;
        if (open === "(") return until("\\)", at + 2, 400);
        if (open === "[") return until("\\]", at + 2, 4000);
        return at + 2;
      }
      case "$": {
        const next = text[at + 1];
        if (next === undefined) return all ? NONE : WAIT;
        if (next === "$") return until("$$", at + 2, 4000);
        if (/\s/.test(next)) return NONE;
        const end = until("$", at + 1, 200, true);
        // "$5" is far more often money than a formula.
        return end === WAIT && /\d/.test(next) ? NONE : end;
      }
      case "`": {
        const ticks = /`+/y;
        ticks.lastIndex = at;
        const open = ticks.exec(text)?.[0] ?? "`";
        return until(open, at + open.length, 100, true);
      }
      case "[": {
        const label = until("]", at + 1, 400, true);
        if (label < 0) return label;
        if (text[label] === undefined) return all ? NONE : WAIT;
        return text[label] === "(" ? until(")", label, 2400, true) : label;
      }
      case "<":
        return /[a-z/]/i.test(text[at + 1] ?? (all ? " " : "a")) ? until(">", at + 1, 200, true) : NONE;
      default:
        return NONE;
    }
  }
}
