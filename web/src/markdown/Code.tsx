import { useEffect, useRef, useState } from "react";
import { CopyButton } from "../pieces/Copy";
import { later } from "../state/later";
import { t } from "../words";

type Highlight = (code: string, language: string) => string | undefined;

let ready: Highlight | undefined;
const loading = () =>
  later(() => import("./highlight")).then((module) => {
    ready = module.highlight;
    return ready;
  });

const LARGEST = 60_000;

/** Colours are added a moment after the text, so they never hold it up. */
export function Code({ code, language, arriving }: { code: string; language: string; arriving: boolean }) {
  const [coloured, setColoured] = useState(() => ({
    code,
    html: language && code.length < LARGEST ? ready?.(code, language) : undefined,
  }));
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const latest = useRef(code);
  latest.current = code;
  useEffect(() => {
    if (!language || code.length > LARGEST || (coloured.code === code && coloured.html !== undefined)) return;
    timer.current ??= setTimeout(
      async () => {
        timer.current = undefined;
        const highlight = ready ?? (await loading());
        const now = latest.current;
        setColoured({ code: now, html: highlight(now, language) ?? "" });
      },
      arriving ? 120 : 0,
    );
  }, [code, language, arriving, coloured]);
  useEffect(() => () => clearTimeout(timer.current), []);

  const usable = coloured.html && code.startsWith(coloured.code);
  return (
    <figure className="code" dir="ltr">
      <figcaption>
        <span>{language}</span>
        <CopyButton text={code} label={t("code.copy")} />
      </figcaption>
      {/* biome-ignore lint/a11y/noNoninteractiveTabindex: wide code has to be scrollable from the keyboard */}
      <pre tabIndex={0}>
        <code>
          {usable && (
            // The highlighter escapes everything it gets and only adds its own spans.
            // biome-ignore lint/security/noDangerouslySetInnerHtml: see above
            <span dangerouslySetInnerHTML={{ __html: coloured.html ?? "" }} />
          )}
          {usable ? code.slice(coloured.code.length) : code}
        </code>
      </pre>
    </figure>
  );
}
