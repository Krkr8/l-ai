/** Scheduled messages to begin with. They are off until somebody switches them on. */
import type { ScheduleWish } from "../state/actions";
import { t } from "../words";

export const EXAMPLES = ["morning", "evening", "weekly"] as const;
export type Example = (typeof EXAMPLES)[number];

const ABOUT: Record<Example, Pick<Required<ScheduleWish>, "days" | "time" | "ahead" | "useful">> = {
  morning: { days: [0, 1, 2, 3, 4, 5, 6], time: "07:30", ahead: 0, useful: 6 },
  evening: { days: [0, 1, 2, 3, 4, 5, 6], time: "20:30", ahead: 1, useful: 3 },
  weekly: { days: [6], time: "18:00", ahead: 7, useful: 24 },
};

/** The app writes these itself. A model words what somebody asks for in their own words. */
export const isReady = (wish: string) => EXAMPLES.some((one) => t(`schedule.${one}_wish`) === wish.trim());

export const wishOf = (example: Example) => ({
  ...ABOUT[example],
  name: t(`schedule.${example}`),
  wish: t(`schedule.${example}_wish`),
  model: null,
  on: true,
  example,
});
