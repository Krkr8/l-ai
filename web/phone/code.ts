/** Where the computer is, as it stands in a code. The engine writes them: `devices.py`. */
export type Far = { to: string; relay: string; own: boolean };

const KNOWN = 1;
const RELAY = /^https?:\/\/[\w.:[\]-]+\/?$/;
const hex = (bytes: Uint8Array) => Array.from(bytes, (one) => one.toString(16).padStart(2, "0")).join("");

/** What stands in a code or in an address that ends with one, and its secret part. */
export function readCode(text: string): { far: Far; secret: string } | undefined {
  const said = text.trim().split("#").at(-1) ?? "";
  if (!/^[\w-]{60,500}$/.test(said)) return;
  let whole: Uint8Array;
  try {
    whole = Uint8Array.from(atob(said.replaceAll("-", "+").replaceAll("_", "/")), (one) => one.charCodeAt(0));
  } catch {
    return;
  }
  const relay = String.fromCharCode(...whole.slice(50));
  if (whole.length < 50 || whole[0] !== KNOWN || (relay && !RELAY.test(relay))) return;
  return {
    far: { to: hex(whole.slice(2, 34)), relay, own: whole[1] === 1 },
    secret: hex(whole.slice(34, 50)),
  };
}
