import { Check, Copy } from "lucide-react";
import { type ReactNode, useEffect, useState } from "react";
import { attempt } from "../state/page";
import { t } from "../words";

function useCopy(text: string): [boolean, () => Promise<void>] {
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(false), 1600);
    return () => clearTimeout(timer);
  }, [copied]);
  const copy = async () => {
    await attempt(navigator.clipboard.writeText(text).then(() => setCopied(true)));
  };
  return [copied, copy];
}

/** The same with words on it. */
export function CopyText({ text, children }: { text: string; children: ReactNode }) {
  const [copied, copy] = useCopy(text);
  return (
    <button type="button" className="button" onClick={copy}>
      {copied ? (
        <>
          <Check size={16} />
          {t("message.copied")}
        </>
      ) : (
        children
      )}
    </button>
  );
}

export function CopyButton({ text, label }: { text: string; label: string }) {
  const [copied, copy] = useCopy(text);
  return (
    <button
      type="button"
      className="icon"
      onClick={copy}
      aria-label={copied ? t("message.copied") : label}
      data-tip={label}
    >
      {copied ? <Check size={16} /> : <Copy size={16} />}
    </button>
  );
}
