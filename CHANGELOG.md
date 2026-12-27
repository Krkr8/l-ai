# Changelog

What changed for people who use L-Ai. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.5.0] - 2026-12-27

### Added

- More connectors let you sign in without a client ID made by hand: those that read about an app on its public page.
- Word, Excel and PowerPoint files, the same kinds from LibreOffice, and e-books (EPUB) can be added to a message. The assistant can also read them in the folder you chose. Hidden sheets and slides are left out.
- **Recently deleted** in the settings, under **Chats and backup**: chats and projects that you deleted can be restored for seven days, or deleted for good at once. Until now, that was only possible for a few seconds.
- A project can have files. Every chat in it can use what they say, without attaching them again.
- The search finds words inside the files of messages and projects, and leads to where they are used.
- **Think longer** can now be switched on and off for models of OpenAI, Google, OpenRouter and DeepSeek too, and their thoughts are shown above the reply.
- **Room for a chat** in the settings, under the models: how much of a long chat a model on your computer can hold at once.
- **Details** below a reply: how much the model read and wrote, how fast a model on your computer wrote it, and what it cost when the provider says so, as OpenRouter does.
- **Size** in the settings of the desktop app, under **General**: how large the text and everything else in the window is. Ctrl with + and − changes it too.
- The first start offers to save everything in a backup every week. It stays off until you want it.
- A password for backups, in the settings under **Chats and backup**. Whoever gets such a file can read nothing without it. The format is open, so other programs can open it with the password too.
- Pictures that a connector answers with are shown in the chat, and models that can see look at them.
- **Save all chats** in the settings, under **Chats and backup**: one ZIP with a Markdown file for each chat, sorted by project.
- **Archive** in the menu of a chat: it leaves the list and can still be found. Writing in it brings it back.
- **Temporary chat**, with the button at the top of a new chat: the search and backups leave it out, and it is gone for good when you end it or quit L-Ai. **Keep** makes a usual chat of it.
- You can write and send the next message while a reply is still being written. It waits above the message box and goes when the reply is finished. Until then you can take it back or send it at once.
- **Saved prompts**: texts that you use again and again. Write / at the beginning of a message to choose one, and make or change them in the settings, under **Assistant**.
- A page with all chats, where you archive, move or delete several at once. It opens with the button beside **Chats** in the sidebar.
- **Show details** in the settings, under **Version and updates**: what helps others to find a mistake, to copy into a report. It has the version, your system and the last errors, and nothing about you.
- **Chats from ChatGPT or Claude** in the settings, under **Chats and backup**: choose the ZIP file with your data that they send you, and your chats are added, with the pictures and files in it. You see what is in it first, and choosing it twice adds nothing twice.
- Two more models by Google to choose from: Gemma 4 E4B, suggested for most computers, and Gemma 4 26B for graphics cards with 16 GB or more.
- **Read aloud** below a reply: your computer speaks it, in 31 languages and with ten voices. It needs a download of 140 MB first. Code, formulas and addresses are left out.
- The interface is in German too. It follows the language of your system, or you choose **Deutsch** in the settings, under **General**.

### Changed

- The settings are seven pages instead of one long one: **General**, **Assistant**, **Models**, **Connectors**, **Chats and backup**, **Other devices** and **Version and updates**.
- With a strong graphics card, a model on your computer holds up to four times as much of a chat before L-Ai sums up the older part.
- With many chats, opening one and the first word of an answer no longer get slower over time.

### Fixed

- The small pictures of the styles in the settings show a conversation again, instead of blocks.
- **In 10 minutes** under a reminder that comes every day no longer makes a second one that comes every day.
- On a slow phone, the end of a chat stays above the message box while the keyboard comes and goes. For a moment, it slipped below it.
- From another device, a model source can no longer be removed together with its key. That is done on the computer itself, like adding one.
- The newest models of OpenAI and Google can use connectors and the other tools of L-Ai.
- An answer of a cloud model that thinks a lot no longer ends early or stays empty.
- “How many days until Easter?” is counted right when a small model names only one of the two days. It made up a number then.
- What you said stays when you open another page and come back while it is still being written down.
- A small model answers in the language you wrote in more reliably. With a main file in Arabic, questions in English were often answered in Arabic.
- LM Studio can be used when it is set to answer only with a key. L-Ai asks for the key, and also sends it when it loads a model or frees the memory.
- A connector on the internet can no longer name a device in your home network as the place to sign in.
- Reminders and scheduled messages go on after a mistake, such as a full disk. One could stop them until the next start.
- In languages other than English, German and Arabic, the assistant can set reminders and use the weather, the calendar and its other tools too.
- On a computer with a slow disk, L-Ai no longer stands still for some seconds when the assistant uses a tool for the first time.
- Speaking works on Windows when the name of your account has letters that Windows isn't set up for, such as Arabic ones.
- The name of a model to download no longer stands squeezed beside what is said about it.
- A scheduled message that begins with “Guten Morgen” no longer looks up tomorrow too, because of the word.

## [0.4.0] - 2026-12-25

### Added

- **What L-Ai uses right now** in the settings, under the models: three bars for the memory, the graphics memory and the work of the graphics card, in the colour of your look.
- After you switch to another model in a chat, each answer says which model wrote it.

### Changed

- A model starts as soon as you choose it, while you still write your question.
- A model that only just doesn't fit on the graphics card answers much faster. Its notes about the chat take half the room, and the part that looks at pictures stays in the computer's memory.
- A model that lies on the graphics card no longer takes the same room in the computer's memory as well.

### Fixed

- Two chats with different models on this computer no longer push each other out of the memory after every step. One answer is finished first, and the other chat says that it waits.
- On Windows, a model no longer becomes many times slower when a game or another program holds much of the graphics memory.
- After you switch to another model, the title of a chat no longer brings the earlier one back into the memory.

## [0.3.1] - 2026-12-25

### Changed

- On the iPhone, the keyboard goes away when you scroll. What you wrote stays.

### Fixed

- On the iPhone, the page no longer drops down and slides back when the keyboard opens. The message box and the text above it now move together with the keyboard.
- Asked about your computer, L-Ai no longer adds which AI models it can run. It tells that only when you ask about models, and then it knows which one it is itself.
- An icon on the Home Screen of an iPhone tries the code it was made with only once.
- When the other computer is away, L-Ai no longer writes an error about it into its log each time.

## [0.3.0] - 2026-12-25

### Added

- L-Ai's own way to your other devices, without another program: **Add a device** shows a code for the iPhone or another computer. Everything is encrypted from one device to the other. Tailscale stays as another way.
- More tools that come with L-Ai: exact sums, reminders, the weather, your calendar, your earlier chats, saving a file, opening programs, music and sound, small Python programs, and a look at your screen. What saves, opens, runs or looks at the screen asks you each time.
- Speak instead of typing. Your words are written down on your computer, after a download of 275 MB.

### Changed

- The web is searched with Parallel first, and with Exa when that doesn't answer. L-Ai reads pages itself.
- A model gets only the tools that fit what you wrote.

### Fixed

- An empty window on one device after L-Ai was updated on the other. If you see it while you update from 0.2.0, quit L-Ai there and start it again.

## [0.2.0] - 2026-12-24

The first public version.

### Added

- Tools that come with L-Ai: it can search the web and read pages, read files in a folder you choose, and see what your computer has. No account and no setup.
- Reply to several passages in one message, each with a comment of its own.
- **Update** in the sidebar when there is a new version.

### Changed

- L-Ai looks for a new version every six hours.
- An answer that is right stays as it is. If one has to be corrected, the new one takes its place in one go.
- A small model gets the time from L-Ai when you ask for it.

### Fixed

- The assistant said that it has no tools, or that it can't see something, and then wrote its answer a second time.
- An empty window after the part of the system that draws the page had crashed.

## 0.1.0 - 2026-12-23

The first build. It was never published.

### Added

- Chats with a model on your computer, with Ollama or LM Studio, or in a cloud: OpenAI, Anthropic, Google, DeepSeek and OpenRouter.
- Suggested models that fit your computer, downloaded with one click.
- A main file that goes along with every chat, with earlier versions.
- Projects with their own instructions, model and connectors.
- Text, code, PDF and picture files in chats.
- Replies to one passage: mark some words in a message and click **Reply**.
- Connectors for apps that speak MCP. Lookups are shown, and every change asks first.
- Messages that come by themselves at a time you choose.
- Search in all chats, and a box for every action with Ctrl K.
- A quick box over any window, an icon beside the clock, and a start together with the computer.
- L-Ai on your iPhone and other computers, through your own Tailscale network.
- Backups in one file, in a documented format, by hand or every week.
- Six styles, each in light and dark. The interface in English and Arabic.
- Signed updates.

[Unreleased]: https://github.com/Krkr8/l-ai/compare/v0.5.0...HEAD
[0.5.0]: https://github.com/Krkr8/l-ai/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/Krkr8/l-ai/compare/v0.3.1...v0.4.0
[0.3.1]: https://github.com/Krkr8/l-ai/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/Krkr8/l-ai/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/Krkr8/l-ai/releases/tag/v0.2.0
