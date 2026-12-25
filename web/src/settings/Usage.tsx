import { type RefObject, useEffect, useId, useRef, useState } from "react";
import * as actions from "../state/actions";
import type { Used } from "../state/types";
import { gigabytes, percent, t } from "../words";

const AGAIN = 1500; // milliseconds between an answer and the next question

/** Asks again and again, but only while somebody can see [place]. */
function useUsed(place: RefObject<HTMLElement | null>): Used | undefined {
  const [used, setUsed] = useState<Used>();
  useEffect(() => {
    let timer = 0;
    let near = false;
    let asking = false;
    const look = async () => {
      clearTimeout(timer);
      if (!near || asking || document.visibilityState !== "visible") return;
      asking = true;
      const found = await actions.used().catch(() => undefined);
      asking = false;
      if (!near) return;
      setUsed(found);
      timer = window.setTimeout(look, AGAIN);
    };
    // A little before it comes into view, so that the numbers are there already.
    const watching = new IntersectionObserver(
      (seen) => {
        near = seen.at(-1)?.isIntersecting ?? false;
        void look();
      },
      { rootMargin: "300px" },
    );
    if (place.current) watching.observe(place.current);
    document.addEventListener("visibilitychange", look);
    return () => {
      near = false;
      clearTimeout(timer);
      watching.disconnect();
      document.removeEventListener("visibilitychange", look);
    };
  }, [place]);
  return used;
}

export function Usage() {
  const place = useRef<HTMLElement>(null);
  const used = useUsed(place);
  const card = used?.card;
  const amount = (one: number | null, all: number) =>
    one === null ? t("usage.unknown") : t("usage.of", { used: gigabytes(one), all: gigabytes(all, true) });
  const ofCard = (said: string) => (card === null ? t("usage.none") : card ? said : "");
  return (
    <section ref={place} id="usage">
      <h2>{t("settings.usage")}</h2>
      <p className="soft">{t("settings.usage_why")}</p>
      <Bar
        name={t("usage.memory")}
        part={used && used.memory.used / used.memory.all}
        said={used ? amount(used.memory.used, used.memory.all) : ""}
      />
      <Bar
        name={t("usage.card_memory")}
        part={card?.all ? (card.used ?? 0) / card.all : 0}
        said={ofCard(card?.all ? amount(card.used, card.all) : t("usage.shared"))}
      />
      <Bar
        name={t("usage.card")}
        about={card?.name}
        part={(card?.load ?? 0) / 100}
        said={ofCard(card?.load == null ? t("usage.unknown") : percent(card.load / 100))}
      />
    </section>
  );
}

/** The words come at once and the numbers a moment later, without moving anything. */
function Bar({ name, about, part = 0, said }: { name: string; about?: string; part?: number; said: string }) {
  const id = useId();
  const full = Math.min(1, Math.max(0, part));
  return (
    <div className="used">
      <span id={id}>
        {name}
        {about && <bdi>{about}</bdi>}
      </span>
      <b>{said || "\u00a0"}</b>
      {/* biome-ignore lint/a11y/useSemanticElements: a <meter> can't take the colours of the look */}
      <div
        className="progress"
        role="meter"
        aria-labelledby={id}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(full * 100)}
        aria-valuetext={said}
      >
        <i style={{ transform: `scaleX(${full})` }} />
      </div>
    </div>
  );
}
