import { Copy, ExternalLink } from "lucide-react";
import { useState } from "react";
import { CopyText } from "../pieces/Copy";
import { Sheet } from "../pieces/Sheet";
import * as actions from "../state/actions";
import { attempt } from "../state/page";
import { t } from "../words";

const ISSUES = "https://github.com/Krkr8/l-ai/issues/new/choose";

/** What helps others to find a mistake. It is shown first, so that nobody copies what they haven't seen. */
export function ForReports() {
  const [text, setText] = useState("");
  const [shown, setShown] = useState(false);
  const show = async () => {
    const found = await attempt(actions.report());
    // The engine doesn't know what shows its page.
    if (!found) return;
    setText(`${found.text}\n\nPage: ${navigator.userAgent}, ${innerWidth} x ${innerHeight}`);
    setShown(true);
  };
  return (
    <>
      <div className="setting">
        <span>
          {t("report.title")}
          <small>{t("report.short")}</small>
        </span>
        <button type="button" className="button" onClick={show}>
          {t("report.show")}
        </button>
      </div>
      <Sheet open={shown} close={() => setShown(false)} title={t("report.title")}>
        <p className="soft">{t("report.why")}</p>
        {/* biome-ignore lint/a11y/noNoninteractiveTabindex: it has to be scrollable from the keyboard */}
        <pre className="report" dir="ltr" tabIndex={0}>
          {text}
        </pre>
        <div className="buttons">
          <a className="button" href={ISSUES} target="_blank" rel="noreferrer">
            <ExternalLink size={16} />
            {t("report.open")}
          </a>
          <CopyText text={text}>
            <Copy size={16} />
            {t("report.copy")}
          </CopyText>
        </div>
      </Sheet>
    </>
  );
}
