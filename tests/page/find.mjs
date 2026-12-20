// How long it takes from a key to the results on the page, in 10,000 messages. node tests/page/find.mjs
import { shots, world } from "./world.mjs";

const w = await world(null, { model: "echo", chats: Array(100).fill(100) });
const { page } = w;
const WORDS = ["tides", "shady balcony", "river 4 km", "الطبخ", "وصفات بسيطة", "nothing like it", "th"];
await page.keyboard.press("Control+k");
await page.getByRole("combobox").waitFor();
const all = [];
for (const text of WORDS) {
  const times = [];
  for (let round = 0; round < 5; round++) {
    times.push(
      await page.evaluate(async (text) => {
        const field = document.querySelector("[role=combobox]");
        const list = document.querySelector("#found");
        const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
        const put = (value) => {
          set.call(field, value);
          field.dispatchEvent(new Event("input", { bubbles: true }));
        };
        const still = () => new Promise((done) => setTimeout(done, 400));
        put("");
        await still();
        const before = performance.now();
        let last = before;
        const watcher = new MutationObserver(() => (last = performance.now()));
        watcher.observe(list, { childList: true, subtree: true, characterData: true });
        put(text);
        await still();
        watcher.disconnect();
        return last - before;
      }, text),
    );
  }
  all.push(...times);
  const found = await page.getByRole("option").count();
  console.log(
    text.padEnd(18),
    times.map((one) => one.toFixed(0).padStart(4)).join(""),
    "ms,",
    found,
    "lines",
  );
}
await page.getByRole("combobox").fill("وصفات بسيطة");
await page.waitForTimeout(300);
await page.screenshot({ path: `${shots}/m4-find-ten-thousand.png` });
await w.close();
const worst = Math.max(...all);
console.log(`slowest ${worst.toFixed(0)} ms`);
if (worst > 100) process.exitCode = 1;
