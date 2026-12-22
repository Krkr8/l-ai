import { useEffect, useState } from "react";
import { later } from "../state/later";

type Render = typeof import("./katex").render;
let ready: Render | undefined;

export function Maths({ text, display }: { text: string; display: boolean }) {
  const [render, setRender] = useState(() => ready);
  useEffect(() => {
    if (!render)
      void later(() => import("./katex")).then((module) => {
        ready = module.render;
        setRender(() => ready);
      });
  }, [render]);
  const Tag = display ? "div" : "span";
  const className = display ? "maths display" : "maths";
  if (!render)
    return (
      <Tag className={className} dir="ltr">
        {text}
      </Tag>
    );
  // biome-ignore lint/security/noDangerouslySetInnerHtml: KaTeX makes this from the formula, with "trust" off
  return <Tag className={className} dir="ltr" dangerouslySetInnerHTML={{ __html: render(text, display) }} />;
}
