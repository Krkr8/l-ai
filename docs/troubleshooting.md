# Troubleshooting

L-Ai says in plain words when something doesn't work, and usually what to do. This page is for the rest.

## Installing and starting

**Windows says "Windows protected your PC".** This is expected, see [Install](install.md#windows). Click **More info**, then **Run anyway**.

**The AppImage says that FUSE is missing.** Start it like this:

```sh
APPIMAGE_EXTRACT_AND_RUN=1 ./L-Ai_*.AppImage
```

**The AppImage does nothing when I double-click it.** It has to be allowed to run: `chmod +x L-Ai_*.AppImage`.

**L-Ai says that a newer version has used this data.** You opened an older L-Ai after a newer one. Install the newest version. Your chats are fine.

**L-Ai says that the file with your chats is damaged.** It started with empty data and kept the damaged file. If you have a backup, restore it under **Settings**, then **Backup**.

**Everything is too small or too large.** Under **Settings**, then **On this desktop**, choose another **Size**, or press **Ctrl +** and **Ctrl −** in the window. **Ctrl 0** goes back to the usual size. In a browser, use the zoom of the browser.

**I closed the window. Is it still running?** Yes, if **Keep running when the window is closed** is on. To end it, use **Quit L-Ai** in the menu of its icon beside the clock, or under **Settings**, then **On this desktop**. Some Linux desktops, such as GNOME, don't show such icons. Open L-Ai again to see its window.

## Models

**The first answer takes long.** The model is read from the disk into memory first. After that it is quicker, until the memory is freed again. You can change when that happens under **Settings**, then **Models**.

**Answers come slowly.** Look under **Settings**, then **Models**: **AI on this computer** says whether the model is loaded on the graphics card, partly there, or runs on the processor. If it isn't completely on the card, choose a smaller model or close programs that use the card. With an NVIDIA card, you can also try CUDA under **Runs on**. If only pictures take long, another program holds much of the card: the part that looks at pictures runs on the processor then, so that the words stay fast.

**"The model stopped by itself."** Most often there isn't enough memory. Close other programs, choose a smaller model, or set **Room for a chat** back to **Best choice**. If it happens with the graphics card only, set **Runs on** to **Processor** to see whether the driver of the card is the reason.

**Ollama or LM Studio isn't found.** The program has to be running. In LM Studio, its server has to be switched on under **Developer**.

**The answer is wrong.** Small models make mistakes and sound sure about them. Try a larger one, or ask it to [search the web](connectors.md#what-comes-with-l-ai).

**The assistant doesn't use my connectors.** Some models can't, and L-Ai says so below the reply. The smallest suggested model that works well with connectors is Qwen3.5 4B. It also helps to name the connector: "Look in Tasks what is due tomorrow".

## Connectors

**"There is no connector at this address."** You may have entered the address of the website. Look for its MCP address; it often ends in `/mcp`.

**Signing in never finishes.** The page in your browser has to lead back to L-Ai on the same computer. So sign in on the computer that L-Ai runs on, not on your phone. If your browser blocked the way back, click **Open it again**.

**"Another program uses port 8750."** Signing in to some apps needs this port. Close the other program, then start L-Ai again.

**"I can't tell whether this went through."** The connection broke while something was being changed. Look in the app itself. L-Ai doesn't try again by itself, because it could happen twice.

## Phone and other computers

**The phone or the other computer can't reach L-Ai.** Check these, in this order:

1. The computer with your chats is on, awake and running L-Ai.
2. Both have internet.
3. The device is still in the list under **Other devices**. If not, add it again.

**"This code doesn't work any more."** Each code works once, and for 15 minutes. Click **Add a device** again for a new one.

**The phone says that this version isn't on the web yet.** You installed a version of L-Ai that isn't published. Install the newest release.

**It is slow on the phone.** A relay passes everything on, and the free ones are slow with large pictures. [A relay of your own](other-devices.md#a-relay-of-your-own) or [Tailscale](other-devices.md#with-tailscale-instead) is quicker.

**With Tailscale it can't be reached.** Tailscale has to be connected on both, with the same account. iPhones sometimes switch it off to save power. **Other devices**, then **Other ways**, on the computer should still say that L-Ai is open to your devices.

**"This computer has a tag in Tailscale."** A computer with a tag belongs to nobody in Tailscale, so L-Ai can't tell who is asking. Remove the tag on Tailscale's page and sign in again.

## Linux

**The quick box has no keys to choose.** On Wayland, programs can't choose keys for the whole desktop. L-Ai shows a command; add a shortcut with it in the keyboard settings of your desktop. With an AppImage, the box takes a moment longer to appear than with the `.deb`.

**L-Ai asks whether it may keep a key in a file.** Your desktop has no keyring, or it is locked. Install and unlock one, such as GNOME Keyring or KWallet, or say yes. The file can only be opened by your account.

## Look at the logs

L-Ai writes down errors in these files in the folder `logs`, inside [the folder with your things](install.md#where-your-things-are):

- `engine.log`: L-Ai itself
- `model.log`: the program that runs model files, since its last start
- `problems.log`: only the errors, without anything about you

The first two hold no chats and no keys, but they can hold names of folders, models and computers. Read through them before you share them.

## Start fresh, or try something without risk

L-Ai can use another folder, so that your own chats stay untouched. Quit L-Ai first, then:

```sh
L_AI_DATA=~/l-ai-test l-ai
```

With an AppImage, write its name instead of `l-ai`. On Windows, in PowerShell:

```powershell
$env:L_AI_DATA = "$HOME\l-ai-test"; & "$env:LOCALAPPDATA\L-Ai\l-ai.exe"
```

## Nothing helped

[Open an issue](https://github.com/Krkr8/l-ai/issues/new/choose). Say what you did, what you saw and what you expected, and add the details from **Settings**, then **Version and updates**, then **Show details**. They hold your version, your system and the last errors, and nothing about you.
