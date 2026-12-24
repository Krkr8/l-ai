# Notes for coding agents

L-Ai is a local app: a Python engine serves a React page on `127.0.0.1`, and a small Tauri shell shows it in a window. `link/` is a small Rust program with iroh that joins the person's own devices.

## Commands

- `npm ci`: install. `uv` fetches Python on its own.
- `npm start`: build the page and run the engine in the browser. `npm run desktop`: in the window.
- `npm run check [repo|web|engine|desktop|link]`: every fast check, side by side. Run it before a commit.
- `cargo build --bins --examples --manifest-path link/Cargo.toml`: once, so that the tests between two devices run too.
- `npm run format`: fix formatting.
- `node scripts/version.mjs 1.2.3`: set the version everywhere.
- `npm run screenshots`: take the pictures of the README and the docs again.
- `npm run test:packaged -- <installer> [newer installer]`: try a built package.

## Conventions

- The engine owns all state and all rules. The page only shows and asks. Never enforce a limit only in the page or in a prompt.
- The shell stays small and gives the page no Tauri commands. Shell and engine talk in lines of JSON over standard input and output.
- No process may outlive the app: see `desktop/src/engine.rs`.
- Every request passes `engine/src/l_ai/guard.py`. New paths are closed by default.
- Texts for people are plain and short. Comments say why, not what.
- Few dependencies, pinned, with a licence that fits MIT, listed in `THIRD_PARTY_NOTICES.md`.
- Use invented data in tests and screenshots, never personal data.
