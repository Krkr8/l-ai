import type { MouseEvent } from "react";

const DOUBLE = 600; // milliseconds. Nobody has read the next card by then
let decided = -Infinity;

/**
 * Whether a click on a card was meant for that card. The second click of a double click lands on whatever moved to
 * that place in the meantime. The browser counts it as a second one only while the same button lies there.
 */
export function meant(event: MouseEvent): boolean {
  if (event.detail > 1) return false;
  if (event.detail && performance.now() - decided < DOUBLE) return false;
  decided = performance.now();
  return true;
}
