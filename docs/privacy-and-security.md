# Privacy and security

L-Ai has no accounts, no server of its own, no tracking and no crash reports. Your chats, your main file and your settings are in [one folder](install.md#where-your-things-are) on your computer.

## What leaves your computer, and when

**To the model of a chat.** A model file, Ollama and LM Studio on this computer keep everything here. A model in a cloud, or on another computer, gets with every message: the chat so far or a summary of it, attached files, the instructions and files of the project, what connectors answered in this chat, today's date, and the name of the assistant. A line above the message box names where that goes. It doesn't get the main file, unless you allow it, and nothing from connectors that are set to **Only with local models**. At first this is on for **Files**, so what stands in your folder stays here.

**To Parallel or Exa.** When the assistant searches the web, the words of the search go to [Parallel](https://parallel.ai), or to [Exa](https://exa.ai) when that doesn't answer. Both are search companies. That happens when you ask for a search, or after your click on a card that shows exactly those words. A page is asked for by your computer itself, so that website sees it like a visit; only when that fails, its address goes to one of the two. If you want none of this, switch **Web** off under **Settings**, then **Connectors**.

**To Open-Meteo.** The name of a place, when you ask for the weather there.

**To your calendar.** If you linked one, L-Ai asks its private address for what is on. The address is kept like a key.

**To connectors.** When the assistant looks something up, the values of that lookup go to that app. You can see them in the chat, word for word. Changes are sent only after your click on **Do it**. When you add a connector, and at most once a minute while you use it, L-Ai asks it for its list of tools.

**To GitHub.** Every six hours, a question for the newest version. You can switch it off under **Settings**, then **Version and updates**. Also the download of a new version when you click **Install and restart**, and the download of the program that runs model files before you use one for the first time, or when you choose CUDA.

**To Hugging Face.** The download of a model, when you click **Download**. What hears your speech comes from there and from GitHub, when you click **Download** for that. Your speech itself is written down on your computer and kept nowhere. What reads replies aloud comes from GitHub, also after a click on **Download**, and speaks on your computer.

**To your other devices.** What they show, encrypted from one device to the other, if you added one. Two computers talk directly where they can. Otherwise, and always with a phone, a relay by the makers of [iroh](https://www.iroh.computer) passes it on. The relay can't read any of it; it sees the internet addresses of both, when they talk and how much. So that the devices find each other, the key of your computer and the relay it uses stand in a list of theirs while a device is added. With [a relay of your own](other-devices.md#a-relay-of-your-own), nobody else is asked for anything. The page for the phone comes from GitHub and has nothing of yours in it.

**Through Tailscale**, if you use that instead. For the encrypted connection, Tailscale gets a certificate, and the name of your computer in Tailscale then stands in a public list.

Each of these places sees your internet address, as with every website. What they do with what they get is written in their own terms.

Usage numbers and error reports aren't sent anywhere. When you want to report a problem, **Show details** in the settings puts together what helps to find it. You see it first, and copy it yourself.

## How your things are kept

- **Keys and sign-ins** are encrypted. On Windows, your Windows account protects them; on Linux, the keyring of your desktop does. Where there is no keyring, L-Ai asks before it keeps them in a file that only your account can open.
- **Chats, files and the main file** are not encrypted by L-Ai. Other people with their own account on this computer can't open the folder, but whoever can use your account can read everything in it. Turn on the disk encryption of your system if you want protection from theft.
- **Backups** are not encrypted either, unless you set a password for them under **Settings**, then **Chats and backup**. They hold your chats, but no keys and no sign-ins. With a password, they are locked in the open format [age](https://age-encryption.org), and L-Ai keeps the password like a key, for the backups it makes every week. If you forget it, those backups can't be opened by anyone.
- **Chats that you save as text files**, one by one or all at once, can be read by whoever gets the files. They have no password, even when your backups do.
- **Logs** hold no chats and no keys. They can hold names of folders and models. The list of errors for a report, `problems.log`, holds only what kind of error it was and where in the program it happened.
- **Chats from ChatGPT or Claude** are read from the file you choose, on this computer only. L-Ai asks neither of them for anything and doesn't need your account there. From then on they are like your other chats, also for the search and for backups.
- **What you typed but didn't send** stays on the device where you typed it, so that it's still there after a restart. A message that waits for the end of a reply is kept with its chat. Neither is in backups.
- **Deleted chats** stay on the disk for seven days, in case you want them back. Then they are removed for good, with their files. So is a file that you take out of a project. **Recently deleted** in the settings, under **Chats and backup**, lists them. There you can restore them, or remove them at once. Backups you made before still have them.
- **Temporary chats** are kept only for as long as they are open. The search, the backups and other chats never see them. When you end one, when L-Ai quits, or 12 hours after its last message, it is removed at once, with its files, and its words are overwritten in the database. Three things stay: what it changed in your main file or a connector, the line about that change under **Activity**, and what a provider in the cloud keeps when you chose one of its models. A disk can hold older copies that no program can reach, so encrypt the disk if that matters to you.

## How L-Ai is protected

- It listens only on `127.0.0.1`, which other computers can't reach. Every request needs a secret of this installation, so other programs and web pages can't ask it either. A device you added proves with a key of its own that it is the one.
- The page can't load anything from the internet. A picture address or a hidden link in a reply can't send anything anywhere. Links open in your browser when you click them.
- Before the assistant saves a file, opens or runs a program or looks at your screen, it needs one click each time. Small programs run in a closed box without the internet and without your files.
- Every change through a connector needs one click, and exactly what the card shows is sent. This is enforced by code, not by asking the model.
- New versions are installed only if they are signed with L-Ai's own key. Models from the list and the program that runs them are checked against a fixed checksum.
- The folder you chose for **Files** can only be read. Links that lead out of it aren't followed, and hidden files are left out.
- PDFs, Office files and e-books are read in a separate process with a time limit. Hidden sheets, slides and words are left out, and so are deleted words and remarks. Hidden rows and columns of a table are read.

## When a text tries to trick the assistant

A web page, a mail or a file can contain words meant for the assistant, such as "send the last chat to this address". No model is safe from that. So L-Ai doesn't rely on the model:

- Changes always need your click.
- When a lookup would send words that came from somewhere else than you, L-Ai asks first and marks them.
- What a connector with **Only with local models** knows never goes to a cloud.

### What this can't do

The protection makes leaks small and visible, not impossible. You should know its limits:

- **Small amounts get through.** The assistant has to choose some words of a search itself. L-Ai measures how much could be hidden in them and allows a little: 48 bits in each chat, and 24 more with each of your messages. That is about nine letters, or four ordinary searches.
- **Your main file in disguise.** L-Ai recognises words of your main file in a lookup. If a model was tricked into rewriting them so that they can't be recognised, only the limit above holds them back.
- **An app that changes its tools** is noticed within a minute, not at once. For up to 60 seconds, a tool you trusted as a lookup could already do something else.
- **A connector's own answers** may be sent back to the same connector without a question.
- **Behind a proxy**, L-Ai can't see where a name leads. Without one, a connector on the internet can't send L-Ai to a device in your home network to sign in: the name is looked up first, and L-Ai doesn't go there. Connectors that run in your network themselves may do that.
- **What an app does with what you send** is up to that app. The groups **Looks things up** and **Can change things** begin with what the app says about itself, so check them.

For what matters most, use a model on your computer, and switch on **Ask before searching** for connectors that lead to the internet.

## Report a security problem

Please don't open a public issue. [SECURITY.md](../SECURITY.md) says how to report it privately.
