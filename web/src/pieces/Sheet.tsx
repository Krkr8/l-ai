import { ChevronLeft, X } from "lucide-react";
import { Dialog } from "radix-ui";
import { type ReactNode, useRef } from "react";
import { t } from "../words";
import { keepFocus } from "./focus";

type Props = {
  open: boolean;
  close: () => void;
  title: string;
  /** Shown before the title when there is something to go back to. */
  back?: (() => void) | undefined;
  /** Asked when it has closed: true when the cursor is somewhere better than where it came from. */
  closed?: () => boolean;
  children: ReactNode;
};

/** Where typing starts: the first field for words. Not on a touch screen, where that would bring up the keyboard. */
export function toFirstField(sheet: Element | null | undefined) {
  if (matchMedia("(pointer: coarse)").matches) return false;
  const field = sheet?.querySelector<HTMLElement>(
    '.inside :is(textarea, input:not([type="checkbox"], [type="radio"], [type="file"], [type="time"])):not(.files *)',
  );
  field?.focus();
  return !!field;
}

/** A window inside the window. On a phone it covers the page from below. */
export function Sheet({ open, close, title, back, closed, children }: Props) {
  // A click beside it closes it, but not when something was entered: that would be gone by accident.
  const entered = useRef(false);
  return (
    <Dialog.Root open={open} onOpenChange={(value) => !value && close()}>
      <Dialog.Portal>
        <Dialog.Overlay className="shade" />
        <Dialog.Content
          className="sheet"
          aria-describedby={undefined}
          onInput={() => {
            entered.current = true;
          }}
          onInteractOutside={(event) => {
            if (entered.current) event.preventDefault();
          }}
          onCloseAutoFocus={(event) => {
            if (closed?.()) event.preventDefault();
            keepFocus();
          }}
          onOpenAutoFocus={(event) => {
            // Not on the cross: Enter would close what was just opened.
            event.preventDefault();
            entered.current = false;
            const sheet = event.currentTarget as HTMLElement;
            if (!sheet.contains(document.activeElement) && !toFirstField(sheet)) sheet.focus();
          }}
        >
          <header>
            {back && (
              <button type="button" className="icon" onClick={back} aria-label={t("add.back")}>
                <ChevronLeft size={19} className="turns" />
              </button>
            )}
            <Dialog.Title>{title}</Dialog.Title>
            <Dialog.Close className="icon" aria-label={t("add.close")}>
              <X size={19} />
            </Dialog.Close>
          </header>
          <div className="inside">{children}</div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
