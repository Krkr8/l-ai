import { Menu, SquarePen } from "lucide-react";
import type { ReactNode } from "react";
import { goTo } from "./side/Sidebar";
import { drawer } from "./state/page";
import { IconButton } from "./talk/Message";
import { t } from "./words";

/** The line above every page. On a phone it also opens the chats and starts a new one. */
export const Top = ({ children, end }: { children?: ReactNode; end?: ReactNode }) => (
  <header className="top">
    <button
      type="button"
      className="icon narrow"
      onClick={() => drawer.set(true)}
      aria-label={t("side.open")}
    >
      <Menu size={20} />
    </button>
    {children}
    <span className="space" />
    {end}
    <div className="narrow">
      <IconButton label={t("side.new")} onClick={() => goTo(null)}>
        <SquarePen size={19} />
      </IconButton>
    </div>
  </header>
);
