# Install

You need a 64-bit PC (x64) with one of these:

- Windows 11. Windows 10 should work too, but nobody has tried it yet.
- a Linux system with glibc 2.35 or newer, which means about 2022 or later: Ubuntu 22.04, Debian 12, Fedora 36, and newer ones

All files are on the page of the [newest release](https://github.com/Krkr8/l-ai/releases/latest).

## Windows

1. Download the file that ends in `x64-setup.exe`. If you like, [check the download](#check-the-download). Then open it.
2. Windows shows "Windows protected your PC". Click **More info**, then **Run anyway**. Your browser may also say that the file isn't often downloaded; choose to keep it.
3. Follow the installer. It installs for your account only and doesn't need an administrator.

The warning appears because the installer isn't signed with a certificate that Windows knows. It says that Windows doesn't know who made the file, not that something is wrong with it.

L-Ai shows its window with Microsoft Edge WebView2, which is part of Windows 11 and of current Windows 10. If it is missing, the installer fetches it from Microsoft.

## Linux, AppImage

The AppImage is one file that runs on any system named above. Put it in a folder where it can stay, such as `~/Applications`, and open a terminal there. If you like, [check the download](#check-the-download). If an older L-Ai lies in the same folder, write out the whole name of the new file instead of the `*`.

```sh
chmod +x L-Ai_*.AppImage
./L-Ai_*.AppImage
```

If it says that FUSE is missing, start it like this:

```sh
APPIMAGE_EXTRACT_AND_RUN=1 ./L-Ai_*.AppImage
```

It then unpacks itself into `/tmp`, which takes about 370 MB there until you restart the computer.

If you move the file later, switch **Start with the computer** off and on again.

## Linux, .deb

For Ubuntu 22.04, Debian 12 and newer ones:

```sh
sudo apt install ./L-Ai_*.deb
```

Then open L-Ai from your list of apps, or run `l-ai`.

## Check the download

Every release has a file called `SHA256SUMS`. Put it in the same folder as your download. It shows that your file is the one on the release page, whole and unchanged.

On Linux:

```sh
sha256sum --check --ignore-missing SHA256SUMS
```

On Windows, open PowerShell in that folder and compare the line it prints with the one in `SHA256SUMS`:

```powershell
Get-FileHash .\L-Ai_*_x64-setup.exe
```

## Updates

L-Ai asks GitHub every six hours whether there is a newer version. When there is one, **Update to …** appears at the bottom of the side bar. You can also ask yourself: **Settings**, then **Version and updates**, then **Check for updates**. There you see what is new. Nothing is downloaded before you click **Install and restart**. L-Ai only installs what is signed with its own key, whatever the download place sends.

The `.deb` can't replace itself. There, the button leads to the download, and you install the new file like the first one.

To stop asking, switch off **Look for new versions**.

## Where your things are

| System  | Folder                     |
| ------- | -------------------------- |
| Windows | `%LOCALAPPDATA%\L-Ai Data` |
| Linux   | `~/.local/share/l-ai`      |

Everything is in there: chats, main file, settings, attached files and downloaded models. Model files you added from elsewhere stay where they are. Backups go to `L-Ai backups` in your documents.

## Bring your chats from ChatGPT or Claude

Both give you your chats when you ask for them:

- ChatGPT: **Settings**, then **Data controls**, then **Export data**. The link comes by email.
- Claude: **Settings**, then **Privacy**, then **Export data**. The link comes by email, too.

Download the ZIP file, then choose it in L-Ai under **Settings**, then **Chats and backup**, then **Choose file**. L-Ai says how many chats are in it before it adds them. Later you can do the same with a newer file: only what is new is added.

Every version of a question or an answer comes along, and so do the pictures and files that are in the ZIP file. Claude leaves most of them out, so only their names are there, and what a document said. What the model thought, what it looked up, and canvases or artifacts are left out.

## Remove L-Ai

- Windows: **Settings** of Windows, then **Apps**, then **L-Ai**, then **Uninstall**.
- `.deb`: `sudo apt remove l-ai`
- AppImage: switch off **Start with the computer**, quit L-Ai, and delete the file.

Your chats stay on the computer. To delete them too, delete the folder from the table above.
