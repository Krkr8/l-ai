import { createRoot } from "react-dom/client";
import { App } from "./App";
import { start, wake } from "./state/store";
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

void start();
document.addEventListener("visibilitychange", wake);
const root = document.getElementById("root");
if (root) createRoot(root).render(<App />);
