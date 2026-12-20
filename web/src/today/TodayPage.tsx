import { CalendarClock, ChevronDown, Trash2 } from "lucide-react";
import { DropdownMenu } from "radix-ui";
import * as actions from "../state/actions";
import { attempt, say } from "../state/page";
import { go } from "../state/route";
import { Top } from "../Top";
import { t } from "../words";
import { ScheduleList } from "./ScheduleList";

/** The line above the chat that collects the scheduled messages. */
export const TodayTop = ({ chat }: { chat: string | null }) => (
  <Top>
    {chat ? (
      <DropdownMenu.Root modal={false}>
        <DropdownMenu.Trigger asChild>
          <button type="button" className="title">
            <span className="one">{t("today.title")}</span>
            <ChevronDown size={15} />
          </button>
        </DropdownMenu.Trigger>
        <DropdownMenu.Portal>
          <DropdownMenu.Content className="menu" align="start" sideOffset={4} collisionPadding={8}>
            <DropdownMenu.Item onSelect={() => go({ at: "settings", part: "scheduled" })}>
              <CalendarClock size={16} />
              {t("schedule.title")}
            </DropdownMenu.Item>
            <DropdownMenu.Item className="danger" onSelect={() => empty(chat)}>
              <Trash2 size={16} />
              {t("today.empty")}
            </DropdownMenu.Item>
          </DropdownMenu.Content>
        </DropdownMenu.Portal>
      </DropdownMenu.Root>
    ) : (
      <h1 className="title">{t("today.title")}</h1>
    )}
  </Top>
);

async function empty(chat: string) {
  if (!(await attempt(actions.deleteChat(chat)))) return;
  say(t("today.emptied"), () => void attempt(actions.restoreChat(chat)));
}

/** Before the first scheduled message has arrived. */
export const TodayPage = () => (
  <main className="talk">
    <TodayTop chat={null} />
    <div className="settings today-start">
      <div className="column">
        <h2>{t("today.start")}</h2>
        <p className="soft">{t("today.why")}</p>
        <ScheduleList />
      </div>
    </div>
  </main>
);
