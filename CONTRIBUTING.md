# Contributing to L-Ai

## What you need

- [Node.js](https://nodejs.org/) 22 or newer
- [uv](https://docs.astral.sh/uv/getting-started/installation/), which also fetches the right Python

Only for the desktop window:

- [Rust](https://rustup.rs/) 1.88 or newer
- On Linux, the libraries of the window. On Ubuntu or Debian:

  ```sh
  sudo apt-get install build-essential libwebkit2gtk-4.1-dev libayatana-appindicator3-dev librsvg2-dev libxdo-dev libssl-dev
  ```

  On Fedora:

  ```sh
  sudo dnf install gcc webkit2gtk4.1-devel libappindicator-gtk3-devel librsvg2-devel libxdo-devel openssl-devel
  ```

- On Windows, the [Microsoft C++ Build Tools](https://visualstudio.microsoft.com/visual-cpp-build-tools/) with "Desktop development with C++"

## Run it

```sh
git clone https://github.com/Krkr8/l-ai.git
cd l-ai
npm ci
npm start
```

`npm start` builds the page, starts the engine and opens L-Ai in your browser. The engine also prints the address. The link in it works once; start L-Ai again for a new one.

To run it in its own window:

```sh
npm run desktop
```

To keep your own chats apart from your experiments, choose another data folder with the environment variable `L_AI_DATA`.

## Check it

```sh
npm run check
```

This runs formatting, linting, type checks and unit tests for all parts. `npm run check engine` runs only one of them: `repo`, `web`, `engine`, `desktop` or `link`. `npm run format` fixes the formatting.

The page is also tested in a real browser, with invented chats and a pretend model. These tests need Node.js 24 or newer:

```sh
npx playwright install chromium
uv sync --project engine
npm run build
npm run test:page
```

The first two lines are needed only once. They fetch the browser for the tests and what the engine needs.

The check for secrets needs [gitleaks](https://github.com/gitleaks/gitleaks), and the checks of the window and the link need Rust with `rustfmt` and `clippy`. Without them, these checks are skipped on your computer and run on GitHub.

## Build the installers

```sh
npm run package
```

On Windows this makes the installer, on Linux an AppImage and a `.deb`. Build Linux packages on Ubuntu 22.04, so that they also run on older systems.

## How it is put together

| Folder    | What is in it                                                                       |
| --------- | ----------------------------------------------------------------------------------- |
| `engine`  | Python: chats, models, connectors, files and the local web server                   |
| `web`     | React and TypeScript: the only interface, for the window, the browser and the phone |
| `desktop` | Rust and Tauri: the window around the engine                                        |
| `link`    | Rust and iroh: the way between a person's own devices                               |
| `tests`   | Tests of the whole app                                                              |
| `scripts` | Building, packaging and checking                                                    |

More about each part, and the rules behind it: [Architecture](docs/architecture.md).

## The pictures in the docs

```sh
npm run build
npm run screenshots
```

This takes all of them again, with invented data. It needs the browser for the tests, see above.

## Sending a change

For something bigger, open an issue first, so that nobody works in vain.

Keep a change small and about one thing. Run `npm run check` and `npm run test:page` first. Say what a person notices, and how you tried it. If people notice it, add a line to `CHANGELOG.md` under `## [Unreleased]`.

By sending a change, you agree that it is published under the [MIT licence](LICENSE). Please also read the [code of conduct](CODE_OF_CONDUCT.md).
