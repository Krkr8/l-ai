/** Shows Markdown as React elements. Nothing a model writes is ever used as HTML, and no picture is loaded. */
import type { Token, Tokens } from "marked";
import { Fragment, memo, type ReactNode, useRef } from "react";
import { t } from "../words";
import { Blocks, type Maths as MathsToken } from "./blocks";
import { Code } from "./Code";
import { Maths } from "./Maths";

const LIVE = 3; // blocks at the end whose words may still be fading in

type MarkdownProps = {
  text: string;
  arriving: boolean;
  /** It was stopped somewhere in the middle, perhaps within bold words. */
  cut?: boolean;
};

export const Markdown = memo(function Markdown({ text, arriving, cut = false }: MarkdownProps) {
  const blocks = useRef<Blocks>(undefined);
  blocks.current ??= new Blocks();
  const tokens = blocks.current.read(text, arriving || cut);
  return (
    <div className="markdown">
      {tokens.map((token, index) => (
        <Block key={index} token={token} live={arriving && index >= tokens.length - LIVE} />
      ))}
    </div>
  );
});

type BlockProps = { token: Token; live: boolean };

const same = (old: BlockProps, now: BlockProps) =>
  old.live === now.live && old.token.raw === now.token.raw && old.token.type === now.token.type;

const Block = memo(function Block({ token: any, live }: BlockProps) {
  const token = any as Tokens.Generic;
  switch (token.type) {
    case "space":
    case "def":
      return null;
    case "heading": {
      // The page has its own headings above these.
      const Tag = `h${Math.min(6, token.depth + 2)}` as "h3";
      return (
        <Tag className={`h${token.depth}`} dir="auto">
          <Inline tokens={token.tokens} live={live} />
        </Tag>
      );
    }
    case "code":
      return <Code code={token.text} language={language(token.lang)} arriving={live} />;
    case "list":
      return <List token={token as Tokens.List} live={live} />;
    case "blockquote":
      return (
        <blockquote dir={way(token.text)}>
          <Many tokens={token.tokens ?? []} live={live} />
        </blockquote>
      );
    case "table":
      return <Table token={token as Tokens.Table} live={live} />;
    case "hr":
      return <hr />;
    case "maths":
      return <Maths text={token.text} display={(any as MathsToken).display} />;
    case "html":
      return (
        <p dir="auto">
          <Html text={token.raw.trimEnd()} />
        </p>
      );
    default:
      return (
        <p dir="auto">
          {token.tokens ? (
            <Inline tokens={token.tokens} live={live} />
          ) : (
            <Plain text={token.raw} live={live} />
          )}
        </p>
      );
  }
}, same);

function Many({ tokens, live }: { tokens: Token[]; live: boolean }) {
  return tokens.map((token, index) => (
    <Block key={index} token={token} live={live && index >= tokens.length - 2} />
  ));
}

/**
 * The direction of something whose parts have directions of their own: a browser leaves those out when it looks for
 * the first letter itself, so an Arabic table would begin at the left.
 */
export function way(text: string): "rtl" | "ltr" | undefined {
  const letter = /\p{L}/u.exec(text)?.[0];
  if (!letter) return undefined;
  return /[\u0590-\u08ff\ufb1d-\ufefc]/.test(letter) ? "rtl" : "ltr";
}

const language = (info: string | undefined) =>
  (info ?? "")
    .trim()
    .split(/[\s{,:]/)[0]
    ?.toLowerCase() ?? "";

function List({ token, live }: { token: Tokens.List; live: boolean }) {
  const Tag = token.ordered ? "ol" : "ul";
  const start = token.ordered && token.start !== 1 ? { start: Number(token.start) || 1 } : {};
  return (
    <Tag dir={way(token.items[0]?.text ?? "")} {...start}>
      {token.items.map((item, index) => (
        <Item key={index} token={item} live={live && index >= token.items.length - 2} />
      ))}
    </Tag>
  );
}

const Item = memo(function Item({ token: any, live }: BlockProps) {
  const token = any as Tokens.ListItem;
  return (
    <li className={token.task ? "task" : undefined}>
      {token.tokens.map((part, index) =>
        // Items look the same with and without empty lines between them, because those may come later.
        part.type === "text" || part.type === "paragraph" ? (
          <div key={index}>
            {/* Not the line itself: WebKit puts the bullet on the side where its text begins. */}
            <bdi>
              <Inline tokens={(part as Tokens.Text).tokens} live={live} />
            </bdi>
          </div>
        ) : part.type === "checkbox" ? (
          <Tick key={index} checked={(part as Tokens.Checkbox).checked} />
        ) : (
          <Block key={index} token={part} live={live} />
        ),
      )}
    </li>
  );
}, same);

const Tick = ({ checked }: { checked: boolean }) => (
  <input type="checkbox" checked={checked} readOnly disabled aria-label={checked ? "✓" : "–"} />
);

function Table({ token, live }: { token: Tokens.Table; live: boolean }) {
  // Widths come from the first lines only: later ones must not move what is already there.
  const sizes = token.header.map((cell, index) => {
    const first = token.rows[0]?.[index]?.text ?? "";
    const least = /^[\d\s.,:%€$£+–-]+$/.test(first) ? 9 : 16;
    return Math.min(44, Math.max(least, cell.text.length + 2, first.length));
  });
  const all = sizes.reduce((sum, size) => sum + size, 0);
  const cell = (one: Tokens.TableCell, index: number, Tag: "th" | "td", fading: boolean) => (
    <Tag key={index} dir="auto" style={one.align ? { textAlign: one.align } : undefined}>
      <Inline tokens={one.tokens} live={fading} />
    </Tag>
  );
  return (
    // biome-ignore lint/a11y/noNoninteractiveTabindex: wide tables have to be scrollable from the keyboard
    <div className="table" tabIndex={0}>
      <table
        dir={way(token.header.map((one) => one.text).join(" "))}
        style={{ minWidth: `${Math.min(all, sizes.length * 11)}ch` }}
      >
        <colgroup>
          {sizes.map((size, index) => (
            <col key={index} style={{ width: `${(100 * size) / all}%` }} />
          ))}
        </colgroup>
        <thead>
          <tr>{token.header.map((one, index) => cell(one, index, "th", live))}</tr>
        </thead>
        <tbody>
          {token.rows.map((row, index) => (
            <Row
              key={index}
              raw={row.map((one) => one.text).join("|")}
              live={live && index >= token.rows.length - 2}
            >
              {(fading) => row.map((one, column) => cell(one, column, "td", fading))}
            </Row>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const Row = memo(
  ({ live, children }: { raw: string; live: boolean; children: (live: boolean) => ReactNode }) => (
    <tr>{children(live)}</tr>
  ),
  (old, now) => old.raw === now.raw && old.live === now.live,
);

// --- inside a line

function Inline({ tokens = [], live }: { tokens?: Token[] | undefined; live: boolean }) {
  return tokens.map((token, index) => (
    <Fragment key={index}>{piece(token as Tokens.Generic, live)}</Fragment>
  ));
}

function piece(token: Tokens.Generic, live: boolean): ReactNode {
  const inner = () => <Inline tokens={token.tokens} live={live} />;
  switch (token.type) {
    case "strong":
      return <strong>{inner()}</strong>;
    case "em":
      return <em>{inner()}</em>;
    case "del":
      return <del>{inner()}</del>;
    case "codespan":
      return (
        <code className={live ? "word" : undefined} dir="ltr">
          {token.text}
        </code>
      );
    case "br":
      return <br />;
    case "maths":
      return <Maths text={token.text} display={(token as unknown as MathsToken).display} />;
    case "link":
      return <Link href={token.href}>{inner()}</Link>;
    case "image":
      // The label is ours, so it has no say in the direction of the line.
      return (
        <Link href={token.href}>
          <bdi>{t("message.image", { name: token.text || token.href })}</bdi>
        </Link>
      );
    case "checkbox":
      return <Tick checked={token.checked} />;
    case "html":
      return <Html text={token.raw} />;
    default:
      return token.tokens ? inner() : <Plain text={token.text ?? token.raw} live={live} />;
  }
}

function Link({ href, children }: { href: string; children: ReactNode }) {
  if (!/^(https?:\/\/|mailto:)/i.test(href)) return children;
  return (
    <a href={href} target="_blank" rel="noreferrer" data-tip={href}>
      {children}
    </a>
  );
}

/** Line breaks are common in tables; all other HTML is shown as it was written. */
const Html = ({ text }: { text: string }) => (/^<br\s*\/?>$/i.test(text.trim()) ? <br /> : text);

const Plain = ({ text, live }: { text: string; live: boolean }) => {
  const shown = plain(text);
  if (!live) return shown;
  // Every word is an element of its own for a moment, so that it can fade in when it comes.
  return shown.split(/(\s+)/).map((word, index) =>
    index % 2 ? (
      word
    ) : word ? (
      <span key={index} className="word">
        {word}
      </span>
    ) : null,
  );
};

/** `&amp;` and the like. A text area turns them into letters without ever making elements. */
function plain(text: string): string {
  if (!/&(?:#\d|#x[\da-f]|[a-z])/i.test(text)) return text;
  const area = document.createElement("textarea");
  area.innerHTML = text.replaceAll("<", "&lt;");
  return area.value;
}
