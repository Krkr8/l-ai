import { Check } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { useComputer, Ways } from "../models/Add";
import { OfferCard } from "../models/Offer";
import { Mark } from "../pieces/Mark";
import { Look } from "../settings/SettingsPage";
import * as actions from "../state/actions";
import { useChosen } from "../state/models";
import { attempt } from "../state/page";
import { useKnown } from "../state/store";
import { t } from "../words";

const COUNT = 3;

/** The first start: a name, a look, a model. Every step can be changed later in Settings. */
export function Welcome() {
  const [step, setStep] = useState(0);
  const loaded = useKnown((known) => known.loaded);
  const heading = useRef<HTMLHeadingElement>(null);
  const was = useRef(step);
  useEffect(() => {
    // People who listen to the page hear where they are.
    if (was.current !== step) heading.current?.focus();
    was.current = step;
  }, [step]);
  if (!loaded) return null;
  const next = () => setStep(step + 1);
  const back = step > 0 ? () => setStep(step - 1) : undefined;
  const finish = () => attempt(actions.changeSettings({ welcomed: true }));
  return (
    <main className="welcome">
      <div className="column" key={step}>
        <Mark size={44} />
        {step === 0 && <NameStep heading={heading} next={next} />}
        {step === 1 && (
          <Step heading={heading} title={t("welcome.look")} back={back}>
            <div className="looks">
              <Look />
            </div>
            <button type="button" className="button main large" onClick={next}>
              {t("welcome.next")}
            </button>
          </Step>
        )}
        {step === 2 && <ModelStep heading={heading} back={back} finish={finish} />}
      </div>
      <div
        className="steps-done"
        role="img"
        aria-label={t("welcome.step", { number: step + 1, count: COUNT })}
      >
        {Array.from({ length: COUNT }, (_, index) => (
          <i key={index} data-on={index <= step || undefined} />
        ))}
      </div>
    </main>
  );
}

type Heading = { heading: React.Ref<HTMLHeadingElement> };
type StepProps = Heading & {
  title: string;
  why?: string;
  back?: (() => void) | undefined;
  later?: (() => void) | undefined;
  children: ReactNode;
};

const Step = ({ heading, title, why, back, later, children }: StepProps) => (
  <>
    <h1 ref={heading} tabIndex={-1}>
      {title}
    </h1>
    {why && <p className="why">{why}</p>}
    {children}
    <div className="row">
      {back && (
        <button type="button" className="quiet" onClick={back}>
          {t("welcome.back")}
        </button>
      )}
      {later && (
        <button type="button" className="quiet" onClick={later}>
          {t("welcome.later")}
        </button>
      )}
    </div>
  </>
);

function NameStep({ heading, next }: Heading & { next: () => void }) {
  const name = useKnown((known) => known.settings.name);
  const [text, setText] = useState(name);
  const save = async () => {
    const wanted = text.trim();
    if (!wanted) return;
    if (wanted === name || (await attempt(actions.changeSettings({ name: wanted })))) next();
  };
  return (
    <Step heading={heading} title={t("welcome.name")} why={t("welcome.name_why")}>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
      >
        <input
          className="input"
          value={text}
          maxLength={40}
          dir="auto"
          aria-label={t("settings.name")}
          onChange={(event) => setText(event.target.value)}
          onFocus={(event) => event.target.select()}
          autoComplete="off"
          // biome-ignore lint/a11y/noAutofocus: the only thing on this page
          autoFocus
        />
        <button type="submit" className="button main large" disabled={!text.trim()}>
          {t("welcome.next")}
        </button>
      </form>
    </Step>
  );
}

type ModelProps = Heading & { back: (() => void) | undefined; finish: () => void };

function ModelStep({ heading, back, finish }: ModelProps) {
  const name = useKnown((known) => known.settings.name);
  const computer = useComputer();
  const { choice } = useChosen(null);
  const coming = useKnown((known) => known.downloads.some((one) => one.id !== "llama.cpp"));
  const [others, setOthers] = useState(false);
  const offer = computer?.offers.find((one) => one.id === computer.suggested);
  const ways = others || (computer && !offer);
  if (choice)
    return (
      <Step heading={heading} title={t("welcome.ready", { model: choice.model.label })} back={back}>
        <Check size={40} className="good" />
        <button type="button" className="button main large" onClick={finish}>
          {t("welcome.start")}
        </button>
      </Step>
    );
  return (
    <Step
      heading={heading}
      title={t("welcome.model", { name })}
      why={t(computer && !offer ? "welcome.no_fit" : "welcome.model_why")}
      back={back}
      later={coming ? undefined : finish}
    >
      {!computer && <p className="soft">{t("welcome.looking")}</p>}
      {computer && offer && <OfferCard offer={offer} computer={computer} main />}
      {computer && !ways && !coming && (
        <button type="button" className="button" onClick={() => setOthers(true)}>
          {t("welcome.other")}
        </button>
      )}
      {ways && !coming && <Ways />}
      {coming ? (
        <button type="button" className="button main large" onClick={finish}>
          {t("welcome.meanwhile")}
        </button>
      ) : null}
    </Step>
  );
}
