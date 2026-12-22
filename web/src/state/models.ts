/** Which models there are, and which one a chat uses. */
import { useMemo } from "react";
import { t } from "../words";
import { freshModel } from "./page";
import { useKnown } from "./store";
import type { Model, Source } from "./types";

export type Choice = { id: string; model: Model; source: Source };

export const sourceName = (source: Source) => (source.id === "here" ? t("model.here") : source.name);

/** Those on this computer come first. */
export function choicesOf(sources: Source[]): Choice[] {
  const all = sources.flatMap((source) =>
    source.models.map((model) => ({ id: `${source.id}/${model.name}`, model, source })),
  );
  const order = (one: Choice) => (one.source.id === "here" ? 0 : one.source.models.every(away) ? 2 : 1);
  return all.sort((a, b) => order(a) - order(b));
}
const away = (model: Model) => model.away;

export function useChoices(): Choice[] {
  const sources = useKnown((known) => known.sources);
  return useMemo(() => choicesOf(sources), [sources]);
}

/** The model for new chats, as long as nothing else is chosen for one of them. */
export function useStandard(): Choice | undefined {
  const choices = useChoices();
  const standard = useKnown((known) => known.settings.model);
  return choices.find((one) => one.id === standard);
}

/** The model a chat uses, or the next new chat, also in a project. [id] can be set without a choice: then it was removed. */
export function useChosen(
  chat: string | null,
  project: string | null = null,
): { id: string | null; choice: Choice | undefined } {
  const choices = useChoices();
  const standard = useKnown((known) => known.settings.model);
  const own = useKnown((known) => known.chats.find((one) => one.id === chat)?.model ?? null);
  const common = useKnown((known) => known.projects.find((one) => one.id === project)?.model ?? null);
  const picked = freshModel.use();
  const fresh = !chat && !project && choices.some((one) => one.id === picked) ? picked : null;
  const id = own ?? common ?? fresh ?? standard;
  return { id, choice: choices.find((one) => one.id === id) };
}
