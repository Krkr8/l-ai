# Other devices

You can use L-Ai on your iPhone and on your other computers, with the same chats. Your computer does the work and keeps everything; the other devices only show it. So it has to be on, awake and running L-Ai.

The way between them is [Tailscale](https://tailscale.com), a separate program by another company that joins your own devices into a private network. It is free for personal use. L-Ai is never opened to the internet.

## Turn it on

On the computer that has your chats, open **Settings**, then **Other devices**. The steps there check themselves off:

1. **Get Tailscale for this computer.** Install it from its own website.
2. **Sign in to Tailscale.** You sign in on its page, in your browser.
3. **Open L-Ai to your devices.** Click **Turn on**. The first time, Tailscale may ask for a yes on its page, and getting a certificate can take a minute.

On Linux, Tailscale may let only the administrator change this. L-Ai then shows a command to run once in a terminal:

```sh
sudo tailscale set --operator=$USER
```

## On your iPhone

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/phone-dark.png">
  <img alt="L-Ai on a phone" src="images/phone-light.png" width="300">
</picture>

1. Get Tailscale from the App Store and sign in with the same account.
2. Scan the code that L-Ai shows in **Other devices** with the camera.
3. In Safari, tap **Share**, then **Add to Home Screen**. From then on, L-Ai opens like an app.

L-Ai was made for the iPhone. The address also opens in the browser of an Android phone, but nobody has tried that yet.

## On another computer

Install L-Ai and Tailscale there, and sign in to Tailscale with the same account. In **Settings**, then **Other devices**, click **Use the L-Ai on my other computer** and choose it from the list. On the very first start you find the same on the first page, below **Continue**.

The app there is then a window to your first computer. What it had of its own stays and comes back with **Use this computer's own L-Ai**.

Or open the address in a browser. **Copy address** on the first computer gives it to you.

## Who gets in

Only devices that are signed in to Tailscale as you. Tailscale tells L-Ai who is asking, and L-Ai turns everybody else away, also other people in your Tailscale network.

Some things can only be done on the computer itself: adding models and connectors, entering keys, restoring backups and changing this access.

L-Ai uses Tailscale Serve, which works only inside your own network. It never uses Tailscale Funnel, which would open it to everybody.

For the encrypted connection, Tailscale gets a certificate. Certificates are listed in public, so the name of your computer in Tailscale can be seen there. Nothing else can.

## Turn it off

**Turn off** in the same place closes the door at once. Tailscale itself stays as it is.
