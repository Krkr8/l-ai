import { ChevronRight, CircleAlert, Cpu, Folder, Globe, History, MonitorCog, Plug, Plus } from "lucide-react";
import { connecting } from "../state/page";
import { go } from "../state/route";
import { useHere, useKnown } from "../state/store";
import type { Connector } from "../state/types";
import { t } from "../words";
import { stateOf } from "./ConnectorPage";

/** The connectors in Settings. */
export function ConnectorList() {
  const connectors = useKnown((known) => known.connectors);
  const here = useHere();
  const theirs = connectors.filter((one) => !one.built_in);
  return (
    <section id="connectors">
      <h2>{t("settings.connectors")}</h2>
      <h3>{t("own.title")}</h3>
      <Rows connectors={connectors.filter((one) => one.built_in)} />
      <h3>{t("own.theirs")}</h3>
      {!theirs.length && <p className="soft">{t("connector.none")}</p>}
      <Rows connectors={theirs} />
      {!here && <p className="soft">{t("devices.connectors_there")}</p>}
      <div className="buttons">
        {here && (
          <button type="button" className="button" onClick={() => connecting.set({ id: null })}>
            <Plus size={16} />
            {t("connect.title")}
          </button>
        )}
        <button type="button" className="button" onClick={() => go({ at: "activity" })}>
          <History size={16} />
          {t("activity.title")}
        </button>
      </div>
    </section>
  );
}

const ICONS = { web: <Globe size={19} />, files: <Folder size={19} />, computer: <MonitorCog size={19} /> };

function Rows({ connectors }: { connectors: Connector[] }) {
  if (!connectors.length) return null;
  return (
    <ul className="rows connectors">
      {connectors.map((one) => {
        const stuck = one.on && one.state !== "ready";
        return (
          <li key={one.id}>
            <button
              type="button"
              data-off={!one.on || undefined}
              onClick={() => go({ at: "connector", connector: one.id })}
            >
              {one.built_in ? (
                ICONS[one.built_in]
              ) : stuck ? (
                <CircleAlert size={19} className="stuck" />
              ) : (
                <Plug size={19} />
              )}
              <span className="two">
                <bdi className="one">{one.name}</bdi>
                <small>
                  {!one.built_in && (
                    <>
                      <bdi dir="ltr">{host(one.address)}</bdi>.{" "}
                    </>
                  )}
                  {stateOf(one)}
                </small>
              </span>
              {one.local_only && (
                <span className="there" data-tip={t("connector.local_only")}>
                  <Cpu size={15} />
                  <span className="wide">{t("connector.local_short")}</span>
                </span>
              )}
              <ChevronRight size={16} className="turns" />
            </button>
          </li>
        );
      })}
    </ul>
  );
}

function host(address: string): string {
  try {
    return new URL(address).host;
  } catch {
    return address;
  }
}
