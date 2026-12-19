import katex from "katex";
import "katex/dist/katex.min.css";

export function render(text: string, display: boolean): string {
  return katex.renderToString(text, {
    displayMode: display,
    throwOnError: false,
    errorColor: "currentColor",
    trust: false,
    strict: false,
    maxSize: 20,
    maxExpand: 300,
  });
}
