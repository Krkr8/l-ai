import { ChevronDown } from "lucide-react";
import { useEffect, useId, useState } from "react";
import { inOneLine, label } from "../connectors/values";
import * as actions from "../state/actions";
import type { Connector, WhatToLookUp } from "../state/types";
import { t } from "../words";

type Props = {
  connector: Connector;
  ahead: number;
  chosen: WhatToLookUp;
  change: (values: Pick<WhatToLookUp, "tool" | "values">) => void;
};

/** What will be looked up at a connector, in words, and a way to look up something else. */
export function Lookup({ connector, ahead, chosen, change }: Props) {
  const [found, setFound] = useState<actions.Preview>();
  const [open, setOpen] = useState(false);
  const id = useId();
  const { state } = connector;
  // biome-ignore lint/correctness/useExhaustiveDependencies: a connector that is ready again has tools again
  useEffect(() => {
    let here = true;
    actions.previewLookup(connector.id, ahead).then(
      (preview) => here && setFound(preview),
      () => {},
    );
    return () => {
      here = false;
    };
  }, [connector.id, ahead, state]);
  if (!found) return <p className="soft looks">&nbsp;</p>;
  if (!found.tools.length)
    return <p className="soft looks">{t("schedule.no_tools", { name: connector.name })}</p>;

  const name = chosen.tool ?? found.tool;
  const tool = found.tools.find((one) => one.name === name);
  const values = (chosen.tool ? chosen.values : found.values) ?? {};
  const set = (key: string, value: string) => {
    const { [key]: _, ...others } = values;
    change({ tool: name, values: value.trim() ? { ...others, [key]: value } : others });
  };
  const inputs = Object.entries(tool?.inputs.properties ?? {}).filter(([key, about]) =>
    simple(about, values[key]),
  );
  return (
    <div className="looks">
      <button
        type="button"
        className="quiet"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen(!open)}
      >
        <span>{tool ? sentence(tool, values) : t("schedule.nothing_fits", { name: connector.name })}</span>
        <ChevronDown size={15} />
      </button>
      {open && (
        <div id={id} className="unfolded">
          <div className="setting">
            <label htmlFor={`${id}-tool`}>{t("schedule.tool")}</label>
            <select
              id={`${id}-tool`}
              className="select"
              value={chosen.tool ?? ""}
              onChange={(event) => {
                const other = found.tools.find((one) => one.name === event.target.value);
                change(other ? { tool: other.name, values: other.values } : { tool: null, values: null });
              }}
            >
              <option value="">{t("schedule.tool_usual")}</option>
              {found.tools.map((one) => (
                <option key={one.name} value={one.name}>
                  {one.title || label(one.name)}
                </option>
              ))}
            </select>
          </div>
          {chosen.tool &&
            inputs.map(([key, about]) => (
              <label key={key} className="line">
                <span>
                  {label(key)}
                  {about.description && <small dir="auto">{about.description.slice(0, 140)}</small>}
                </span>
                <input
                  className="input"
                  dir="auto"
                  value={text(values[key])}
                  onChange={(event) => set(key, event.target.value)}
                />
              </label>
            ))}
          {chosen.tool && <p className="soft">{t("schedule.values_why")}</p>}
        </div>
      )}
    </div>
  );
}

const text = (value: unknown) => (value === undefined || value === null ? "" : String(value));

/** Values that fit into one field. Lists and groups are left as they are. */
const simple = (about: { type?: unknown }, value: unknown) =>
  typeof value !== "object" && ![about.type].flat().some((one) => one === "object" || one === "array");

function sentence(tool: { name: string; title: string }, values: Record<string, unknown>): string {
  const what = tool.title || label(tool.name);
  const sent = inOneLine(values);
  return sent ? `${what}. ${sent}` : what;
}
