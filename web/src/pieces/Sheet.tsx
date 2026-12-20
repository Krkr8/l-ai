import { ChevronLeft, X } from "lucide-react";
import { Dialog } from "radix-ui";
import type { ReactNode } from "react";
import { t } from "../words";

type Props = {
  open: boolean;
  close: () => void;
  title: string;
  /** Shown before the title when there is something to go back to. */
  back?: (() => void) | undefined;
  children: ReactNode;
};

/** A window inside the window. On a phone it covers the page from below. */
export const Sheet = ({ open, close, title, back, children }: Props) => (
  <Dialog.Root open={open} onOpenChange={(value) => !value && close()}>
    <Dialog.Portal>
      <Dialog.Overlay className="shade" />
      <Dialog.Content className="sheet" aria-describedby={undefined}>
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
