import { expect, it } from "vitest";
import { readCode } from "./code";

// The engine writes the same one in test_devices.py.
const CODE =
  "AQGrq6urq6urq6urq6urq6urq6urq6urq6urq6urq6urqzAxMjM0NTY3ODlhYmNkZWZodHRwczovL3JlbGF5LmV4YW1wbGUub3JnLw";

it("reads what the engine writes", () => {
  const found = {
    far: { to: "ab".repeat(32), relay: "https://relay.example.org/", own: true },
    secret: "30313233343536373839616263646566", // gitleaks:allow
  };
  expect(readCode(CODE)).toEqual(found);
  expect(readCode(` https://example.org/l-ai/#${CODE}\n`)).toEqual(found);
});

it("takes nothing else", () => {
  for (const one of [
    "",
    "hello",
    CODE.slice(0, 40),
    `B${CODE.slice(1)}`,
    `${CODE.slice(0, -4)}____`,
    "x".repeat(100),
  ])
    expect(readCode(one)).toBeUndefined();
});
