import { createRoot } from "react-dom/client";
import { App } from "./App";
import { awayPage, fitAboveKeyboard } from "./pieces/phone";
import { Quick } from "./quick/Quick";
import { start, wake } from "./state/store";
import { type Language, speak, useLanguage } from "./words";
import "./styles/fonts.css";
import "./styles/colours.css";
import "./styles/page.css";
import "./styles/talk.css";
import "./styles/markdown.css";
import "./styles/over.css";
import "./styles/settings.css";
import "./styles/models.css";
import "./styles/notes.css";
import "./styles/connectors.css";
import "./styles/today.css";
import "./styles/devices.css";
import "./styles/quick.css";

document.addEventListener("visibilitychange", wake);
addEventListener("online", wake);
fitAboveKeyboard();
awayPage();

const [, first, second] = location.hash.split("/");
/** Every text is asked for anew in another language, so the page begins anew. What it knows stays. */
function Page() {
  const language = useLanguage();
  return first === "quick" ? <Quick key={language} clear={second === "clear"} /> : <App key={language} />;
}

const root = document.getElementById("root");
const begin = () => {
  void start();
  if (root) createRoot(root).render(<Page />);
};
// The engine has sent along which language it is.
void speak((document.documentElement.dataset.language as Language) ?? "system").then(begin, begin);
