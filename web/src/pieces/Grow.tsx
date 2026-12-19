import { type KeyboardEvent, type Ref, useLayoutEffect, useRef } from "react";

type Props = {
  value: string;
  onChange: (value: string) => void;
  label: string;
  hint?: string;
  autoFocus?: boolean;
  onEnter: () => void;
  onEscape?: () => void;
  ref?: Ref<HTMLTextAreaElement>;
};

const touch = matchMedia("(hover: none) and (pointer: coarse)");

/** A text field as high as its text. The height comes from a hidden copy, so nothing has to be measured. */
export function Grow({ value, onChange, label, hint, autoFocus, onEnter, onEscape, ref }: Props) {
  const own = useRef<HTMLTextAreaElement>(null);
  useLayoutEffect(() => {
    const area = own.current;
    if (!autoFocus || !area) return;
    area.focus();
    area.setSelectionRange(area.value.length, area.value.length);
  }, [autoFocus]);
  const key = (event: KeyboardEvent) => {
    if (event.key === "Escape" && onEscape) {
      event.stopPropagation();
      onEscape();
    }
    // On a phone, the keyboard's own key starts a new line and the button sends.
    if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing || touch.matches) return;
    event.preventDefault();
    onEnter();
  };
  return (
    <div className="grow" data-value={value.slice(0, 4000)}>
      <textarea
        ref={(area) => {
          own.current = area;
          if (typeof ref === "function") ref(area);
          else if (ref) ref.current = area;
        }}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={key}
        aria-label={label}
        placeholder={hint}
        rows={1}
        dir="auto"
        enterKeyHint={touch.matches ? "enter" : "send"}
      />
    </div>
  );
}
