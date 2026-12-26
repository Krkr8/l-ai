import { Info } from "lucide-react";
import { Popover } from "radix-ui";
import type { Message } from "../state/types";
import { dollars, t } from "../words";

/** What a reply took, for whoever wants to know. Only what the model or its provider said is here. */
export function Details({ message, model }: { message: Message; model?: string }) {
  const { read, written, seconds, cost } = message.usage ?? {};
  const tokens = (count?: number) => count !== undefined && t("details.tokens", { count });
  const pace = written && written > 9 && seconds ? written / seconds : 0; // a few words say little about it
  const rows = [
    [t("details.model"), model && <bdi>{model}</bdi>],
    [t("details.read"), tokens(read)],
    [t("details.written"), tokens(written)],
    [
      t("details.speed"),
      pace && t("details.pace", { count: pace < 10 ? +pace.toFixed(1) : Math.round(pace) }),
    ],
    [t("details.cost"), cost !== undefined && dollars(cost)],
  ] as const;
  if (!message.usage) return null;
  return (
    <Popover.Root>
      <Popover.Trigger asChild>
        <button type="button" className="icon" aria-label={t("details.title")} data-tip={t("details.title")}>
          <Info size={16} />
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          className="details"
          align="start"
          sideOffset={6}
          collisionPadding={10}
          aria-label={t("details.title")}
        >
          <dl>
            {rows.map(
              ([name, value]) =>
                value && (
                  <div key={name}>
                    <dt>{name}</dt>
                    <dd>{value}</dd>
                  </div>
                ),
            )}
          </dl>
          <p>{t("details.why")}</p>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
