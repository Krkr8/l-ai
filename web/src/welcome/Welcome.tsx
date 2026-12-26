import { Check, MonitorSmartphone } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { useComputer, Ways } from "../models/Add";
import { OfferCard } from "../models/Offer";
import { Mark } from "../pieces/Mark";
import { Folder } from "../settings/Backup";
import { OtherComputer } from "../settings/Devices";
import { Look } from "../settings/SettingsPage";
import * as actions from "../state/actions";
import { useChosen } from "../state/models";
import { attempt } from "../state/page";
import { get, useDesktop, useKnown } from "../state/store";
import { t } from "../words";

/** Another language makes the page anew, and it has to go on where it was. */
const at = { step: 0, elsewhere: false };

/** The first start: a name, a look, backups, a model. Every step can be changed later in Settings. */
export function Welcome() {
  const [step, setStep] = useState(at.step);
  const [elsewhere, setElsewhere] = useState(at.elsewhere);
  const desktop = useDesktop();
  const loaded = useKnown((known) => known.loaded);
  const backup = useKnown((known) => known.backup); // only the computer itself knows about them
  const heading = useRef<HTMLHeadingElement>(null);
  const was = useRef(step);
  useEffect(() => {
    Object.assign(at, { step, elsewhere });
    return () => {
      if (get().settings.welcomed) Object.assign(at, { step: 0, elsewhere: false });
    };
  }, [step, elsewhere]);
  useEffect(() => {
    // People who listen to the page hear where they are.
    // The first step has a field that takes the focus itself.
    if (was.current !== step && step > 0) heading.current?.focus();
    was.current = step;
  }, [step]);
  const goElsewhere = (there: boolean) => {
    setElsewhere(there);
    requestAnimationFrame(() => heading.current?.focus());
  };
  if (!loaded) return null;
  const steps = backup
    ? (["name", "look", "backup", "model"] as const)
    : (["name", "look", "model"] as const);
  const now = steps[step];
  const next = () => setStep(step + 1);
  const back = step > 0 ? () => setStep(step - 1) : undefined;
  const finish = () => attempt(actions.changeSettings({ welcomed: true }));
  if (elsewhere)
    return (
      <main className="welcome">
        <div className="column" key="elsewhere">
          <Mark size={44} />
          <Step
            heading={heading}
            title={t("devices.other")}
            why={t("welcome.other_why")}
            back={() => goElsewhere(false)}
          >
            <div className="elsewhere">
              <OtherComputer />
            </div>
          </Step>
        </div>
      </main>
    );
  return (
    <main
      className="welcome"
      onKeyDown={(event) => {
        if (event.key !== "Enter" || event.target !== heading.current) return;
        event.currentTarget.querySelector<HTMLElement>("button.main")?.click();
      }}
    >
      <div className="column" key={step}>
        <Mark size={44} />
        {now === "name" && (
          <NameStep heading={heading} next={next} other={desktop ? () => goElsewhere(true) : undefined} />
        )}
        {now === "look" && (
          <Step heading={heading} title={t("welcome.look")} back={back}>
            <div className="looks">
              <Look />
            </div>
            <button type="button" className="button main large" onClick={next}>
              {t("welcome.next")}
            </button>
          </Step>
        )}
        {now === "backup" && backup && (
          <Step
            heading={heading}
            title={t("welcome.backup")}
            why={t("welcome.backup_why")}
            back={back}
            later={next}
          >
            <Folder folder={backup.folder} />
            <button
              type="button"
              className="button main large"
              onClick={async () => {
                if (await attempt(actions.changeSettings({ weekly_backups: true }))) next();
              }}
            >
              {t("welcome.backup_yes")}
            </button>
          </Step>
        )}
        {now === "model" && <ModelStep heading={heading} back={back} finish={finish} />}
      </div>
      <div
        className="steps-done"
        role="img"
        aria-label={t("welcome.step", { number: step + 1, count: steps.length })}
      >
        {steps.map((one, index) => (
          <i key={one} data-on={index <= step || undefined} />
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

type NameProps = Heading & { next: () => void; other: (() => void) | undefined };

function NameStep({ heading, next, other }: NameProps) {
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
      {other && (
        <button type="button" className="quiet other" onClick={other}>
          <MonitorSmartphone size={17} />
          {t("devices.other")}
        </button>
      )}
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
        {/* biome-ignore lint/a11y/noAutofocus: the only thing on this page, and what was clicked before is gone */}
        <button type="button" className="button main large" autoFocus onClick={finish}>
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
