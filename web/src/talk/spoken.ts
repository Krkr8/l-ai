/** What is read aloud of a reply: words only. Nobody can listen to code, a formula or the address of a page. */
import type { Token, Tokens } from "marked";
import { Blocks } from "../markdown/blocks";

/** One line for each paragraph, heading, item and row. */
export const toSay = (markdown: string): string[] => lines(new Blocks().read(markdown, false));

function lines(tokens: Token[]): string[] {
  return tokens
    .flatMap((any): string[] => {
      const token = any as Tokens.Generic;
      switch (token.type) {
        case "code":
        case "hr":
        case "def":
        case "space":
        case "html":
        case "maths":
        case "checkbox":
          return [];
        case "list":
          return (token as Tokens.List).items.flatMap((item, at) => {
            const [first = "", ...rest] = lines(item.tokens);
            const start = Number((token as Tokens.List).start) || 1;
            return [token.ordered ? `${start + at}. ${first}` : first, ...rest];
          });
        case "blockquote":
          return lines(token.tokens ?? []);
        case "table": {
          const { header, rows } = token as Tokens.Table;
          return [header, ...rows].map((row) => line(row.map((cell) => words(cell.tokens)).join(", ")));
        }
        default:
          return token.tokens ? words(token.tokens).split("\n").map(line) : [line(letters(token.raw))];
      }
    })
    .filter(Boolean);
}

function words(tokens: Token[]): string {
  return tokens
    .map((any): string => {
      const token = any as Tokens.Generic;
      switch (token.type) {
        case "br":
          return "\n";
        case "html":
          return /^<br/i.test(token.raw) ? "\n" : "";
        case "image":
        case "checkbox":
          return "";
        case "maths":
          return plain(token.text);
        case "codespan":
          return token.text;
        case "link": {
          const said = words(token.tokens ?? []);
          return /^(?:[\w-]+(?:\.[\w-]+)+|\[?\d+\]?)$/.test(said.trim()) ? "" : said; // only says where it is from
        }
        default:
          return token.tokens ? words(token.tokens) : letters(token.text ?? token.raw);
      }
    })
    .join("");
}

/** What was left empty goes, and every line ends like a sentence, so that the voice makes a pause. */
function line(text: string): string {
  const said = text
    .replace(/[([](?:[\s,;–-]|\band\b)*[)\]]/g, "")
    .replace(/\s+/g, " ")
    .replace(/ (?=[.,;:!?،؛؟])/g, "")
    .trim();
  return !/[\p{L}\p{N}]/u.test(said) ? "" : /[.,;:!?…،؛؟。！？।]["'”’»)\]]*$/.test(said) ? said : `${said}.`;
}

const LETTERS: Record<string, string> = { amp: "&", lt: "<", gt: ">", quot: '"', "#39": "'", nbsp: " " };
const letters = (text: string) =>
  text.replace(/&(amp|lt|gt|quot|#39|nbsp);/g, (_, name) => LETTERS[name] ?? "");

const SIGNS: Record<string, string> = {
  times: "×",
  cdot: "·",
  div: "÷",
  approx: "≈",
  rightarrow: "→",
  to: "→",
  pm: "±",
  "%": "%",
  $: "$",
};
/** A formula that is only numbers, words and simple signs. Others can't be said. */
function plain(maths: string): string {
  const said = maths
    .replace(/\\(?:text|mathrm)\{([^{}]*)\}/g, "$1")
    .replace(/\\([a-z]+|[%$])/gi, (whole, name) => SIGNS[name] ?? whole);
  return /[\\{}^_]/.test(said) ? "" : said;
}

const MOST = 300; // letters in one piece
const USUAL = 220;

/** A piece is spoken at once. The first is short, so that it begins soon; later ones come while another is heard. */
export function inPieces(all: string[]): string[] {
  const reader = new Intl.Segmenter(undefined, { granularity: "sentence" });
  const pieces: string[] = [];
  let piece = "";
  const done = () => {
    if (piece.trim()) pieces.push(piece.trim());
    piece = "";
  };
  for (const one of all) {
    for (const { segment } of reader.segment(one))
      for (const part of short(segment)) {
        if (piece.length + part.length > USUAL) done();
        piece += part;
        if (!pieces.length && piece.trim().length > 5) done(); // "1." alone is no sentence
      }
    if (piece) piece = `${piece.trimEnd()}\n`;
  }
  done();
  return pieces;
}

/** Whoever writes without a full stop is still read, with a break at a comma or between two words. */
function short(sentence: string): string[] {
  if (sentence.length <= MOST) return [sentence];
  const part = sentence.slice(0, MOST);
  const at = Math.max(part.search(/[,;:،؛][^,;:،؛]*$/) + 1, 0) || part.lastIndexOf(" ") + 1 || MOST;
  return [sentence.slice(0, at), ...short(sentence.slice(at))];
}
