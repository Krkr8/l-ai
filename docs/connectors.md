# Connectors

A connector lets your assistant look things up and do things. Some [come with L-Ai](#what-comes-with-l-ai); others you [add yourself](#add-one).

## What comes with L-Ai

You find them in **Settings**, under **Connectors**, and can switch each of them off. A model gets only those that fit what you wrote.

L-Ai sees that from the words of a message in English, German and Arabic. When you write in another language, the model gets all that are switched on, and decides itself. L-Ai can't tell then whether you asked for a search or a reminder, so each of them asks first.

These only look, and are used without asking when you ask for something they know:

- **Web** searches the web and reads pages. The words of a search go to [Parallel](https://parallel.ai), or to [Exa](https://exa.ai) when that doesn't answer. Both are search companies on the internet, and no account is needed. Pages are read from your computer, and through these two only when that fails. When you didn't ask for a search, it asks first. Addresses in your own network are never opened.
- **Files** reads in one folder that you choose, with everything in it: texts, tables, code, PDFs and Office files. Nothing outside that folder can be opened, and hidden files are left out. What it reads stays with models on your computer, unless you switch off **Only with local models**.
- **Calendar** sees what is on, through the private link that your calendar app gives you. It can't change anything.
- **Earlier chats** finds what was said before, when you speak of it.
- **Weather** knows it for now and for the next ten days. The name of the place goes to [Open-Meteo](https://open-meteo.com), a free weather service.
- **Calculator** works out sums and dates exactly, which models are bad at.
- **Computer specs** tells which processor, memory and graphics card you have, and which models run on them. The name of your computer isn't in it.

These do something:

- **Reminders** tells you at the right time, on the desktop and in the app. L-Ai has to be running for that; what came while it was off is told at the next start.
- **Save files** writes a new file into a folder. You see all of it first and click **Save**. It never writes over another file.
- **Apps and media** opens a program after your click, and plays, pauses or changes the volume.
- **Screen** takes one picture of your screen after your click, for models that can see. On Linux the desktop itself may ask you once too. If you said no there, change it in the privacy settings of your system.
- **Small programs** lets a model write a little Python for work on lists, tables and texts, and run it after your click. It runs closed off: without the internet, without your files, and for ten seconds at most. It needs a small download first.

If you add a web search of your own, L-Ai uses that one instead.

## Your own

A connector of your own leads to another app, such as a task list or a calendar. The app has to speak [MCP](https://modelcontextprotocol.io) and have an address. You find that address on the app's website, often under "MCP", "AI" or "Integrations".

### Add one

1. Open **Settings**, scroll to **Connectors** and click **Add a connector**.
2. Paste the address, for example `https://example.org/mcp`, and give it a name. The assistant knows it by this name, so a plain one such as "Tasks" works best. Click **Connect**.
3. If the app wants to know who you are, L-Ai opens the app's own page in your browser. You sign in there. L-Ai never sees your password.
4. Look at what the connector can do, and click **Use it like this**.

Nothing of a connector is used before step 4.

**Advanced** is for apps that gave you a client ID or an access token. If such an app asks for a callback address, use `http://127.0.0.1:8750/callback`.

## What it may do

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/connector-dark.png">
  <img alt="A connector for the web with two tools under the heading Looks things up" src="images/connector-light.png" width="560">
</picture>

L-Ai puts the tools of a connector into two groups:

- **Looks things up**: used without asking, except [in some cases](#why-a-lookup-sometimes-asks). The chat always shows what was sent.
- **Can change things**: asks you every time.

The groups come from what the app says about its tools and from their names. An app can be wrong about that, or lie. So check the groups, and move a tool with its arrow if it is in the wrong one. A tool whose name sounds like more than reading is marked. You can also switch single tools off.

If the app changes a tool later, L-Ai notices within a minute and doesn't use it until you have looked at it again.

## An example

You added a task list as "Tasks" and write:

> What is left to do before the weekend? And I want to bake bread, so I need flour and yeast.

The assistant looks in Tasks. You see that as a line, and a click shows exactly what was sent and what came back. Then it wants to add a task, and you see a card:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/card-dark.png">
  <img alt="A card that asks: Do this in Tasks? Create task, with the title Buy flour and yeast, its due date and priority, and the buttons Do it and No" src="images/card-light.png" width="680">
</picture>

- **Do it** does this one thing, once, with exactly these values.
- **No** does nothing, and the assistant is told.
- If you just go on writing, nothing is done either.

Afterwards the card says what happened. If the connection broke in the middle, it says that it is unclear whether the change went through. Then look in the app itself. L-Ai never repeats a change on its own.

When an app answers with pictures, up to four of them are shown in the chat. A model that can see looks at them too; a small one gets only the last ones. Sounds and other files in an answer are only mentioned.

**Settings**, then **Connectors**, then **Activity** lists everything your connectors did, with the time. A click on an entry shows what was sent, what came back and in which chat.

## Why a lookup sometimes asks

A lookup sends words to another app. A web page or a mail could try to talk the assistant into sending something private that way. So L-Ai asks first when the words of a lookup didn't come from you, and marks them. With **Ask before searching**, it also asks whenever you didn't ask for a search yourself. Only a clear order counts as asking for one, such as “Search the web for …”. If you write that you don't want a search, there is none. This is on for **Web**, and you can switch it on or off for every connector. One **No** is enough: L-Ai then answers without looking anything up.

This protection has limits. They are written down in [Privacy and security](privacy-and-security.md#what-this-cant-do).

## Only with local models

With this switch, what a connector knows never reaches a model in a cloud. This also counts for older answers in the same chat, and it stays that way for them when you switch it off later. L-Ai switches it on by itself for connectors that look like mail.

## Projects

In a project you can choose which connectors its chats may use.

## Remove one

**On** switches a connector off without forgetting anything. **Remove** also deletes its sign-in from your computer. Those that come with L-Ai can be switched off, but not removed. What it was used for stays in your chats.

## For people who run their own server

L-Ai speaks MCP over HTTP: the specification of 2026-07-28 and the older ones back to 2024-11-05. Addresses have to begin with `https`, except for a server on the same computer. For signing in, L-Ai uses OAuth with PKCE. It takes the client ID you enter. Without one, it gives its public page `https://krkr8.github.io/l-ai/client.json` as the client ID if your server reads those, or registers itself if your server allows dynamic client registration. Servers that run as a local command aren't supported.
