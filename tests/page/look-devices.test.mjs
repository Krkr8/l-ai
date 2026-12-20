// How the screens about other devices look: the way there, the code, and a computer that is away.
import { everyLook } from "./looks.mjs";
import { tailnet } from "./net.mjs";
import { until } from "./world.mjs";

const button = (where, name) => where.getByRole("button", { name, exact: true });
const nets = new Map();

everyLook(
  "other devices",
  async (t) => {
    const net = await tailnet(t, { state: "NeedsLogin" });
    nets.set(net.env.L_AI_TAILSCALE, net);
    return { env: net.env };
  },
  async ({ page, engine }, { look }) => {
    const net = nets.get(engine.env.L_AI_TAILSCALE);
    const remote = (what) =>
      page.evaluate((value) => fetch("/api/remote", { method: "POST", body: JSON.stringify(value) }), {
        do: what,
      });
    const part = page.locator("#devices");
    await page.goto(`${engine.address}/#/settings/devices`);
    await button(part, "Sign in to Tailscale").waitFor();
    await look("sign-in");
    net.set({ state: "Running", denied: true });
    await remote("look");
    await button(part, "Turn on").click();
    await part.getByText("sudo tailscale set").waitFor();
    await look("operator");
    net.set({ denied: false });
    await button(part, "Try again").click();
    await part.getByRole("img", { name: "Code for the camera of your phone" }).waitFor({ timeout: 60_000 });
    await look("open");
    await part.getByRole("button", { name: "Use the L-Ai on my other computer" }).click();
    await page.getByText("No L-Ai was found.").waitFor({ timeout: 20_000 });
    await look("other-computer");
    await page.keyboard.press("Escape");
    await page.waitForTimeout(500); // the colours are kept for the next page
    await page.goto(`${engine.address}/away.html`);
    await page.route("**/api/state", (route) => route.abort());
    await look("away");
    await page.unroute("**/api/state");
    await page.goto(`${engine.address}/#/settings/devices`);
    await remote("off");
    await until(() => !Object.keys(net.read().serve.Web).length, "Tailscale to lead nowhere");
    net.set({ state: "NeedsLogin" });
    await remote("look");
  },
);
