import { ArrowDownToLine, Check } from "lucide-react";
import * as actions from "../state/actions";
import { attempt } from "../state/page";
import { useKnown } from "../state/store";
import type { Computer, Offer } from "../state/types";
import { size, t } from "../words";
import { Fetching } from "./Fetching";

function fits(offer: Offer, computer: Computer): string {
  if (offer.fits === "no") return t("offer.no");
  if (offer.fits === "slow") return t("offer.slow");
  const card = computer.cards.reduce((best, one) => (one.memory > best.memory ? one : best), {
    name: "",
    memory: 0,
    maker: "",
  });
  if (offer.fits === "card") return t("offer.card", { card: card.name });
  return t("offer.memory", { memory: size(Math.ceil(computer.memory / 2 ** 30) * 1e9, 0) });
}

/** A model that L-Ai can fetch. While it is on its way, the same card shows how far it is. */
export function OfferCard({ offer, computer, main }: { offer: Offer; computer: Computer; main?: boolean }) {
  const download = useKnown((known) => known.downloads.find((one) => one.id === offer.id));
  const here = useKnown((known) =>
    known.sources.some(
      (source) =>
        source.id === "here" &&
        source.models.some(
          (one) =>
            one.name === offer.id || (one.label.toLowerCase() === offer.name.toLowerCase() && !one.missing),
        ),
    ),
  );
  if (download)
    return (
      <div className="offer" data-main={main || undefined}>
        <Fetching one={download} />
      </div>
    );
  return (
    <div className="offer" data-main={main || undefined}>
      <div className="about">
        <strong>{offer.name}</strong>
        {!main && computer.suggested === offer.id && (
          <span className="suggested">{t("offer.suggested")}</span>
        )}
        <p>
          {fits(offer, computer)}{" "}
          {t("offer.about", { size: size(offer.size), maker: offer.maker, licence: offer.licence })}{" "}
          <a href={offer.page} target="_blank" rel="noreferrer">
            {t("offer.source")}
          </a>
        </p>
      </div>
      {here ? (
        <span className="there">
          <Check size={16} /> {t("add.added")}
        </span>
      ) : (
        <button
          type="button"
          className={main ? "button main" : "button"}
          disabled={offer.fits === "no"}
          onClick={() => attempt(actions.fetchModel(offer.id))}
        >
          <ArrowDownToLine size={16} />
          {t("offer.get")}
        </button>
      )}
    </div>
  );
}
