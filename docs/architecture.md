# Architecture

L-Ai has three parts, and a helper for other devices. The **engine** does everything. The **page** is the only interface. The **shell** is a small program that shows the page in a window.

```mermaid
flowchart LR
    subgraph computer["Your computer"]
        shell["Shell<br/>Rust, Tauri<br/>window, tray, quick box, updates"]
        page["Page<br/>React<br/>shows and asks"]
        engine["Engine<br/>Python<br/>all state, all rules"]
        data[("Data folder<br/>SQLite, main.md, files")]
        llama["llama-server<br/>runs a model file"]
        programs["Ollama, LM Studio"]
        way["l-ai-link<br/>Rust, iroh"]
        serve["Tailscale Serve"]
    end
    phone["Your phone or laptop<br/>the same page"]
    subgraph internet["The internet"]
        clouds["Models in a cloud"]
        connectors["Connectors<br/>MCP servers"]
    end

    shell -- "starts it; lines of JSON" --> engine
    shell -- "shows" --> page
    page -- "HTTP on 127.0.0.1" --> engine
    engine --> data
    engine -- "starts it" --> llama
    engine --> programs
    engine --> internet
    engine -- "starts it" --> way
    phone -- "encrypted, directly or over a relay" --> way --> engine
    phone --> serve --> engine
```

## The rules behind it

- **The engine decides, the page shows.** Every limit and every permission is checked in the engine. A changed page or a second page can't get around them.
- **A model only asks.** Whether a tool is used, a line is saved or a value is sent is decided by code. No safety depends on a prompt.
- **Replies belong to the engine.** They go on when the page is closed, and every open page sees them at the same time.
- **No process outlives the app.** When the shell ends or crashes, the engine ends, and so do the programs it started.
- **Nothing is open.** The engine listens on `127.0.0.1` only, and new paths are closed by default.

## The engine

`engine/src/l_ai`, in Python with Starlette and SQLite. It also runs without the shell, and then the page is opened in a browser. `engine.py` puts the parts together. The important ones:

| Modules                                  | What they do                                                                                              |
| ---------------------------------------- | --------------------------------------------------------------------------------------------------------- |
| `guard.py`                               | Lets in this installation and nobody else                                                                 |
| `server.py`, `api*.py`, `hub.py`         | The API for the page, and the numbered events that keep all open pages up to date                         |
| `store.py`, `migrations/`                | The database, and how an older one becomes a newer one                                                    |
| `chats.py`, `replies.py`, `context.py`   | Chats as trees of messages, writing replies, fitting a chat into what a model can hold                    |
| `ahead.py`                               | The next message, written while a reply is still being written                                            |
| `prompts.py`                             | Texts that the person uses again and again                                                                |
| `models/`, `sources.py`                  | One interface for every kind of model: OpenAI's, Anthropic's and Ollama's protocol                        |
| `local.py`, `catalog.py`, `downloads.py` | Running model files with llama.cpp, the suggested models, downloads with checksums                        |
| `pictures.py`                            | Makes pictures that others sent small and safe, in a process of its own                                   |
| `connectors.py`, `link.py`, `signing.py` | Connectors, the MCP protocol, signing in                                                                  |
| `outcomes.py`                            | How a call of a tool ended, and loading the large MCP library without stopping anything else              |
| `network.py`                             | Keeps addresses that somebody else names out of the person's own network                                  |
| `builtin.py`, `own/`                     | What comes with L-Ai: the web, files, reminders, the calculator and the others, hearing and speaking      |
| `dealing.py`, `actions.py`               | What a reply does with tools: what happens at once, what waits for a click                                |
| `reach.py`, `seen.py`, `turns.py`        | Which tools go along with a reply, what came back, and how that is kept                                   |
| `checks.py`, `claims.py`, `remarks.py`   | Whether an answer can stay: what it claims, and what the model hears when that isn't so                   |
| `questions.py`                           | What a message asks, tells or wants, as far as its words show it                                          |
| `origins.py`, `leaks.py`                 | Where the words of a lookup come from, and how much could be hidden in them                               |
| `mainfile.py`, `projects.py`, `files.py` | The main file with its versions, projects, attached files                                                 |
| `scheduled.py`, `facts.py`, `wording.py` | Messages that come by themselves                                                                          |
| `devices.py`, `remote.py`, `window.py`   | The person's other devices, over L-Ai's own way and through Tailscale; being a window to another computer |
| `vault.py`                               | Keeps keys encrypted                                                                                      |
| `backup.py`, `backups.py`                | The [backup format](backup-format.md), making and restoring backups                                       |
| `export.py`                              | Chats as Markdown files, one or all of them                                                               |
| `report.py`                              | What a person can copy for a report about a problem, without anything about them                          |
| `imports.py`                             | Chats from the files that ChatGPT and Claude give out, brought into the shape of a backup                 |
| `locked.py`                              | Files that open only with a password, in the format of age                                                |

### What happens with a message

1. The page sends the text to the engine, with a key of its own, so that sending twice doesn't write it twice.
2. The engine saves it and starts the reply. It puts together what the model gets: the main file, the instructions and files of the project, the chat or a summary of its older part, and the tools that fit.
3. The model answers in pieces. Each one is saved and sent to every open page as an event.
4. If the model asks for a tool, `dealing.py` decides. A lookup runs at once, unless `origins.py` finds words in it that didn't come from the person. A change becomes a card and waits.
5. After a click on **Do it**, the engine reads the values of the card from the database and sends exactly those. Then the model goes on with the result.
6. When the reply ends, `checks.py` compares what it claims with what really happened. If something isn't so, the model hears why and answers once more.

## The page

`web/src`, in React and TypeScript, built with Vite. The same page runs in the window, in a browser and on a phone. `state/store.ts` holds what is known and applies the events of the engine; everything else shows a part of that. All texts are in `words/`, in English, German and Arabic, and a test checks that none is missing.

A reply that is being written is split into blocks, so that only the last one is drawn again. Long chats draw only the messages near the visible part.

## The shell

`desktop/src`, in Rust with Tauri. It starts the engine with `--shell`. The two talk in lines of JSON over standard input and output; when the shell is gone, its end of the pipe closes and the engine ends. The page gets no Tauri commands at all, so it can do no more in the window than in a browser.

The shell also has the icon beside the clock, the quick box, notifications, the start with the computer and the installation of signed updates.

## The data folder

| Name          | What it is                                          |
| ------------- | --------------------------------------------------- |
| `l-ai.db`     | Chats, settings, connectors, encrypted keys         |
| `main.md`     | The main file                                       |
| `files/`      | Attached files, named by their checksum             |
| `models/`     | Downloaded models, unless another folder was chosen |
| `programs/`   | llama.cpp                                           |
| `logs/`       | Errors, without chats                               |
| `session.key` | The secret that lets the page in                    |

## Tests

- `engine/tests`: the engine, with pretend models and connectors from `tests/fakes`.
- `tests/page`: the page in a real browser, with the real engine.
- `tests/desktop`: the built installers, on clean Windows and Linux systems.
- `tests/quality`: questions to real small models, to see how well they work with L-Ai. They need a model and are run by hand.
