import { Check, ChevronDown } from "lucide-react";
import { Select } from "radix-ui";
import { language } from "../words";

type Props<T extends string | number> = {
  id?: string;
  value: T;
  options: readonly { value: T; name: string }[];
  change: (value: T) => unknown;
};

/** One of a few, in a list that looks like the rest of L-Ai. The key before each value lets one of them be empty. */
export const Choice = <T extends string | number>({ id, value, options, change }: Props<T>) => (
  <Select.Root
    value={`=${value}`}
    onValueChange={(to) => {
      const found = options.find((one) => `=${one.value}` === to);
      if (found) change(found.value);
    }}
    dir={language().startsWith("ar") ? "rtl" : "ltr"}
  >
    <Select.Trigger id={id} className="select">
      <span className="one">
        <Select.Value />
      </span>
      <ChevronDown size={14} />
    </Select.Trigger>
    <Select.Portal>
      <Select.Content
        className="menu choice"
        position="popper"
        sideOffset={4}
        collisionPadding={8}
        align="end"
      >
        <Select.Viewport>
          {options.map((one) => (
            <Select.Item key={one.value} value={`=${one.value}`}>
              <span className="one" dir="auto">
                <Select.ItemText>{one.name}</Select.ItemText>
              </span>
              <Select.ItemIndicator>
                <Check size={15} />
              </Select.ItemIndicator>
            </Select.Item>
          ))}
        </Select.Viewport>
      </Select.Content>
    </Select.Portal>
  </Select.Root>
);
