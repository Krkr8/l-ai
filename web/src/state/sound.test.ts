import { expect, it } from "vitest";
import { packed, unpacked } from "./sound";

const TONE =
  "707777770501808090989abbbcbcbccbbabbbbab9a88214435444334334432322323120199bccdbcccbbbcbcbbacabab9a09104235443434432433332422120190bacdbcbdbccbcbbbbbacaba98918314553533334343334";

it("makes a recording a quarter as large for a slow way", async () => {
  // The first samples of `tone(1)` in test_speech.py, which turns the same bytes back into sound.
  const samples = Float32Array.from(
    { length: 176 },
    (_, at) => Math.trunc(32767 * 0.3 * Math.sin(at / 9)) / 32767,
  );
  const file = new Uint8Array(await packed(samples).arrayBuffer());
  expect(new TextDecoder().decode(file.slice(0, 8))).toBe("L-AiADP1");
  expect(Array.from(file.slice(8), (one) => one.toString(16).padStart(2, "0")).join("")).toBe(TONE);
  expect((await packed(new Float32Array()).arrayBuffer()).byteLength).toBe(8);
});

it("makes sound of it again", async () => {
  const samples = Float32Array.from({ length: 4000 }, (_, at) => 0.3 * Math.sin(at / 9));
  const again = unpacked(await packed(samples).arrayBuffer());
  expect(again.rate).toBe(22_050);
  expect(again.samples.length).toBe(4000);
  const away = samples.reduce((sum, one, at) => sum + Math.abs(one - (again.samples[at] ?? 9)), 0) / 4000;
  expect(away).toBeLessThan(0.01);
});
