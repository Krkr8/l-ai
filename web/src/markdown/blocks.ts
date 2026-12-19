/** Splits Markdown into blocks. While text arrives only its last blocks are read again. */
import { Marked, type Token, type TokenizerExtension } from "marked";
import remend from "remend";

export type Maths = { type: "maths"; raw: string; text: string; display: boolean };

const display: TokenizerExtension = {
  name: "maths",
  level: "block",
  start: (text) => text.match(/(?:^|\n)[ \t]*(?:\$\$|\\\[)/)?.index,
  tokenizer(text) {
    const found = /^[ \t]*(?:\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\])[ \t]*(?:\n+|$)/.exec(text);
    if (!found) return undefined;
    return { type: "maths", raw: found[0], text: found[1] ?? found[2], display: true };
  },
};

const inline: TokenizerExtension = {
  name: "maths",
  level: "inline",
  start: (text) => text.match(/\$|\\\(|\\\[/)?.index,
  tokenizer(text) {
    const found =
      /^(?:\$\$([^\n]+?)\$\$|\\\[([^\n]+?)\\\]|\\\(([^\n]+?)\\\)|\$((?!\s)(?:\\.|[^$\n\\])+?(?<!\s))\$(?![\d\p{L}]))/u.exec(
        text,
      );
    if (!found) return undefined;
    const shown = found[1] ?? found[2];
    return {
      type: "maths",
      raw: found[0],
      text: shown ?? found[3] ?? found[4],
      display: shown !== undefined,
    };
  },
};

const reader = new Marked({
  gfm: true,
  breaks: true,
  extensions: [display, inline],
  // A line of dashes below text would turn that text into a heading after it was shown.
  tokenizer: { lheading: () => undefined },
});

const LAST = 3; // blocks that new text can still change

export class Blocks {
  private text = "";
  private tokens: Token[] = [];

  read(text: string, arriving: boolean): Token[] {
    let kept: Token[] = [];
    let from = 0;
    if (this.text && text.startsWith(this.text)) {
      if (text.length === this.text.length && !arriving) return this.tokens;
      kept = this.tokens.slice(0, -LAST);
      for (const token of kept) from += token.raw.length;
    }
    const rest = text.slice(from);
    const whole = arriving
      ? remend(rest, { linkMode: "text-only", images: false, links: false, katex: false })
      : rest;
    this.tokens = [...kept, ...reader.lexer(whole)];
    this.text = text;
    return this.tokens;
  }
}
