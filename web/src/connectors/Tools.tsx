import { ArrowDown, ArrowUp, TriangleAlert } from "lucide-react";
import { useId, useState } from "react";
import { Toggle } from "../models/Picker";
import type { ConnectorTool } from "../state/types";
import { t } from "../words";
import { label, seen } from "./values";

export type Choice = { changes: boolean; on: boolean };
/** Without [change] they can only be looked at. */
type Props = {
  tools: ConnectorTool[];
  change?: ((tool: ConnectorTool, to: Choice) => void) | undefined;
  /** Whether the person wants to be asked before a search. */
  asks?: boolean;
};

/** The tools of a connector in two groups. The person has the last word about which is which. */
export function Tools({ tools, change, asks }: Props) {
  const groups = [
    [false, "connector.looks", asks ? "connector.looks_asked" : "connector.looks_why"],
    [true, "connector.changes", "connector.changes_why"],
  ] as const;
  return (
    <div className="tools">
      {groups.map(([changes, name, why]) => {
        const inside = tools.filter((one) => one.changes === changes);
        if (!inside.length) return null;
        return (
          <section key={name}>
            <h3>{t(name)}</h3>
            <p className="soft">{t(why)}</p>
            <ul>
              {inside.map((tool) => (
                <Tool key={tool.name} tool={tool} change={change} />
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}

function Tool({ tool, change }: { tool: ConnectorTool; change: Props["change"] }) {
  const id = useId();
  const [whole, setWhole] = useState(false);
  const name = seen(tool.title) || label(tool.name);
  const move = t(tool.changes ? "connector.to_looks" : "connector.to_changes", { name });
  return (
    <li data-off={!tool.on || undefined}>
      <div className="two">
        {change ? (
          <label htmlFor={id} dir="auto">
            {name}
          </label>
        ) : (
          <span dir="auto">{name}</span>
        )}
        {tool.description && (
          <button
            type="button"
            className="about"
            data-whole={whole || undefined}
            onClick={() => setWhole(!whole)}
            aria-expanded={whole}
            dir="auto"
          >
            {seen(tool.description)}
          </button>
        )}
        {tool.doubtful && !tool.changes && (
          <small className="careful">
            <TriangleAlert size={14} />
            {t("connector.doubtful")}
          </small>
        )}
        {tool.state === "changed" && <small>{t("connector.tool_changed")}</small>}
      </div>
      {change ? (
        <>
          <button
            type="button"
            className="icon"
            aria-label={move}
            data-tip={move}
            onClick={() => change(tool, { changes: !tool.changes, on: tool.on })}
          >
            {tool.changes ? <ArrowUp size={16} /> : <ArrowDown size={16} />}
          </button>
          <Toggle id={id} on={tool.on} change={(on) => change(tool, { changes: tool.changes, on })} />
        </>
      ) : (
        !tool.on && <span className="there">{t("connector.off")}</span>
      )}
    </li>
  );
}
