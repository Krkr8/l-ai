# L-Ai

A calm home for your AI chats, on your own computer. You bring the model and the tools; L-Ai keeps everything on your machine.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/chat-dark.png">
  <img alt="A chat in L-Ai. The assistant looked in a task list, listed what is due before the weekend, and asks before it adds a new task." src="docs/images/chat-light.png">
</picture>

L-Ai is a desktop app for Windows and Linux. It is for people who want one quiet place for their AI chats and who want to know where their words go. There are no accounts, and there is no server of ours.

- **Your model.** Use a model file, [Ollama](https://ollama.com), [LM Studio](https://lmstudio.ai), or a key for OpenAI, Anthropic, Google, DeepSeek or OpenRouter. If you have none, L-Ai suggests a free one that fits your computer. Models that run elsewhere are always marked.
- **It can do things by itself.** It searches the web, works out sums, sets reminders, and knows the weather, your calendar, your earlier chats and what your computer has. It reads files in a folder you choose. Before it saves a file, opens a program, runs one or looks at your screen, it asks. No account and no setup.
- **Speak instead of typing.** What you say is written down on your computer and goes nowhere else.
- **Listen instead of reading.** Your computer reads a reply aloud, in 31 languages.
- **Your tools.** Paste the address of any app that speaks [MCP](https://modelcontextprotocol.io), such as a task list, and your assistant can look things up there. It asks before every change and shows the exact values.
- **One main file.** Write down what every chat should know. It is a plain Markdown file.
- **The rest of it.** Projects, search in all chats, attached files, messages that come by themselves at a time you choose, a quick box over any window, backups, chats brought along from ChatGPT or Claude, and an interface in English, German and Arabic.

![The six styles: Graphite, Onyx, Emerald, Burgundy, Petrol and Cognac](docs/images/styles.png)

## Install

You need a 64-bit PC (x64) with Windows 11, or a Linux system from 2022 or later, such as Ubuntu 22.04 or Fedora 36. Windows 10 should work too, but nobody has tried it yet. To run a model on the computer itself, have at least 8 GB of memory, which is enough for the smallest suggested model. The next one works better with connectors and needs a graphics card with 6 GB, or 12 GB of memory: [Models](docs/models.md).

Get the file for your system from the [newest release](https://github.com/Krkr8/l-ai/releases/latest).

### Windows

1. Download the file that ends in `x64-setup.exe`. If you like, [check the download](docs/install.md#check-the-download). Then open it.
2. Windows shows "Windows protected your PC". Click **More info**, then **Run anyway**.
3. Follow the installer. It doesn't need an administrator.

The warning appears because L-Ai isn't signed with a certificate that Windows knows. Such certificates cost money every year, and this is a free project.

### Linux

On any system, use the file that ends in `.AppImage`. Put it in a folder where it can stay, and open a terminal there. If you like, put `SHA256SUMS` from the same page beside it, and check that the file is whole and unchanged:

```sh
sha256sum --check --ignore-missing SHA256SUMS
```

Then start it:

```sh
chmod +x L-Ai_*.AppImage
./L-Ai_*.AppImage
```

If it says that FUSE is missing, as on Ubuntu, put `APPIMAGE_EXTRACT_AND_RUN=1 ` in front of the second line.

On Ubuntu 22.04, Debian 12 and newer ones, you can install the `.deb` instead:

```sh
sudo apt install ./L-Ai_*.deb
```

More about both files, about updates and about removing L-Ai: [Install](docs/install.md).

## First steps

1. Give your assistant a name, then choose a language and a look.
2. Choose a model. **Download** gets the suggested one, which runs on your computer and costs nothing. It is 2 to 7 GB. Under **Other ways** you can use a model you already have, or a cloud. Then click **Start**.
3. Write something. The first answer can take a minute or more, because L-Ai fetches the program that runs models once.

Then have a look at the **Main file** in the sidebar, and write a few lines about yourself. In **Settings** you also find the keys for the quick box, under **On this desktop**, and **Backup**.

When you close the window, L-Ai keeps running, so that your scheduled messages arrive. In **Settings**, under **On this desktop**, you can change that, or end L-Ai with **Quit L-Ai**.

## Bring your own model

Open **Settings**, scroll to **Models** and click **Add a model**.

| You have                                       | Choose                                                     |
| ---------------------------------------------- | ---------------------------------------------------------- |
| A GGUF file                                    | **A model file**. It stays where it is; nothing is copied  |
| Ollama or LM Studio                            | Its name. The program has to be running                    |
| Another server that speaks like OpenAI's       | **Another address**                                        |
| A key for OpenAI, Anthropic, Google and others | Its name under **In a cloud**. The provider may charge you |

Details, and which models suit which computer: [Models](docs/models.md).

## Add a connector

Searching the web, reading a folder and looking at the computer [come with L-Ai](docs/connectors.md#what-comes-with-l-ai). For everything else:

1. Open **Settings**, scroll to **Connectors** and click **Add a connector**.
2. Paste the MCP address of the app, give it a name and click **Connect**.
3. Sign in on the app's own page if it asks.
4. Look at what it can do. Everything under **Looks things up** is used without asking, except [in some cases](docs/connectors.md#why-a-lookup-sometimes-asks), such as a web search you didn't ask for. Everything under **Can change things** asks you every time. Click **Use it like this**.

Now click **New chat** and ask for something, such as "What is due tomorrow?". Details and an example: [Connectors](docs/connectors.md).

## On your phone and laptop

L-Ai can open the same chats on your iPhone and on another computer. Open **Settings**, scroll to **Other devices** and click **Add a device**: scan the code with the iPhone, or paste it on the other computer. Only devices you added get in, and everything between them is encrypted. Your computer has to be on. More about it: [Other devices](docs/other-devices.md).

## What leaves your computer

With a model on your computer, your chats don't leave it. This is what can:

| What                                                                                                                                                               | Where to                                                              | When                                                            |
| ------------------------------------------------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------------------------------- | --------------------------------------------------------------- |
| Your chat with its files, the instructions and files of its project, and what connectors answered in it, for a chat with a model in a cloud or on another computer | The provider or computer you chose                                    | With every message. The chat says so above the box              |
| Your main file, for the same                                                                                                                                       | The same                                                              | Only if you switch it on. It is off at first                    |
| The words of a web search                                                                                                                                          | Parallel or Exa, search companies                                     | When you ask for a search, or after your yes                    |
| A request for a page to read                                                                                                                                       | The website, or Parallel or Exa if that fails                         | The same                                                        |
| The name of a place                                                                                                                                                | Open-Meteo, a weather service                                         | When you ask for the weather there                              |
| A request for your calendar, if you linked one                                                                                                                     | Where your calendar is                                                | When you ask what is on, and for scheduled messages             |
| The values shown in the chat, when a connector is used                                                                                                             | That connector                                                        | Lookups mostly at once, changes only after your yes             |
| A request for its list of tools                                                                                                                                    | That connector                                                        | When you add it, and while you use it                           |
| What your phone or laptop shows, encrypted, if you added one                                                                                                       | Your own devices, directly, over a relay of iroh or through Tailscale | While you use L-Ai there                                        |
| Where your computer can be found, by its key, for the same                                                                                                         | A list of the makers of iroh                                          | While a device is added                                         |
| The name of your computer in Tailscale, if you use that                                                                                                            | A public list of certificates                                         | When you turn that on                                           |
| A request for a model you download                                                                                                                                 | Hugging Face                                                          | When you click **Download**                                     |
| A request for the program that runs model files                                                                                                                    | GitHub                                                                | Before the first answer of a model file, and if you choose CUDA |
| A request for what hears speech, reads aloud, or runs small programs                                                                                               | GitHub and Hugging Face                                               | When you click **Download** for it                              |
| A question for the newest version of L-Ai                                                                                                                          | GitHub                                                                | Every six hours. You can switch it off                          |
| A request for the new version itself                                                                                                                               | GitHub                                                                | When you click **Install and restart**                          |

Each of these places sees your internet address, as with every website. There is no tracking and there are no crash reports. More, with the limits of the protection: [Privacy and security](docs/privacy-and-security.md).

## Limits

- L-Ai doesn't read answers aloud. There is no macOS version and no app from a mobile store.
- Small models make mistakes. L-Ai checks dates, asks before changes and says when a claim isn't true, but it can't make a small model clever. Counts, totals and dates go wrong most often, so look at the list itself when it matters.
- The phone needs your computer to be on. That part was made for the iPhone; nobody has tried an Android phone yet. There is no sync between two computers with their own chats.
- Connectors have to be reachable at an address. MCP servers that run as a local command aren't supported.

## Help

Look at [Troubleshooting](docs/troubleshooting.md) first. If that doesn't help, [open an issue](https://github.com/Krkr8/l-ai/issues/new/choose). Please report security problems [privately](SECURITY.md).

All documents: [Install](docs/install.md) · [Models](docs/models.md) · [Connectors](docs/connectors.md) · [Main file and projects](docs/main-file-and-projects.md) · [Scheduled messages](docs/scheduled-messages.md) · [Other devices](docs/other-devices.md) · [Privacy and security](docs/privacy-and-security.md) · [Troubleshooting](docs/troubleshooting.md)

## Build it yourself

You need [Node.js](https://nodejs.org/) 22 or newer and [uv](https://docs.astral.sh/uv/getting-started/installation/).

```sh
git clone https://github.com/Krkr8/l-ai.git
cd l-ai
npm ci
npm start
```

This opens L-Ai in your browser. For the window, the installers and the tests, see [CONTRIBUTING.md](CONTRIBUTING.md). Contributions are welcome. More for programmers: [Architecture](docs/architecture.md) · [Backup format](docs/backup-format.md) · [Releasing](docs/releasing.md)

## Licence

[MIT](LICENSE). L-Ai uses the work of many others: [Third-party notices](THIRD_PARTY_NOTICES.md).
