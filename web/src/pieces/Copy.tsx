import { Check, Copy } from "lucide-react";
import { useEffect, useState } from "react";
import { attempt } from "../state/page";
import { t } from "../words";

export function CopyButton({ text, label }: { text: string; label: string }) {
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(false), 1600);
    return () => clearTimeout(timer);
  }, [copied]);
  const copy = async () => {
    await attempt(navigator.clipboard.writeText(text).then(() => setCopied(true)));
  };
  return (
    <button
      type="button"
      className="icon"
      onClick={copy}
      aria-label={copied ? t("message.copied") : label}
      title={label}
    >
      {copied ? <Check size={16} /> : <Copy size={16} />}
    </button>
  );
}
