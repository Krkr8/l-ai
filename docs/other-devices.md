# Other devices

You can use L-Ai on your iPhone and on your other computers, with the same chats. Your computer does the work and keeps everything; the other devices only show it. So it has to be on, awake and running L-Ai.

## On your iPhone

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/phone-dark.png">
  <img alt="L-Ai on a phone" src="images/phone-light.png" width="300">
</picture>

1. On the computer that has your chats, open **Settings**, then **Other devices**, and click **Add a device**.
2. Scan the code with the camera of your iPhone. It opens a page in Safari.
3. Tap **Share**, then **Add to Home Screen**. On newer iPhones, Share is behind the three dots or lines beside the address, and **Add to Home Screen** may be under **View More**.
4. Open L-Ai from the Home Screen. It connects by itself, now and every time after.

You need iOS 17.4 or newer, and no other app. L-Ai was made for the iPhone. The page also opens on an Android phone, but nobody has tried that yet.

Already on your Home Screen, and you need a new code? Scan it, tap **Copy the code**, and paste it into L-Ai on the Home Screen.

## On another computer

1. On the computer that has your chats, open **Settings**, then **Other devices**, and click **Add a device**, then **Copy code**.
2. Get the code to the other computer, for example with a note that only you can read.
3. Install L-Ai there. In **Settings**, then **Other devices**, click **Use the L-Ai on my other computer**, paste the code and click **Connect**. On the very first start you find the same on the first page, below **Continue**.

The app there is then a window to your first computer. What it had of its own stays and comes back with **Use this computer's own L-Ai**.

## Who gets in

Only devices that you added. A code works once, and for 15 minutes. Whoever has it in that time gets to your chats, so don't give it to anybody. With the code, both devices learn each other's key, and from then on they know each other by that.

**Other devices** lists them. **Remove** closes the door for one of them at once.

Some things can only be done on the computer itself: adding models and connectors, entering keys, restoring backups and adding or removing devices.

## How they find each other

L-Ai uses [iroh](https://www.iroh.computer), which is free and open. Two computers talk to each other directly where that works, and it mostly does. Where it doesn't, and always with a phone, a relay passes on what they say. Everything is encrypted from one device to the other, so the relay can't read any of it. It sees the internet addresses of both, when they talk and how much. L-Ai uses the free relays of the makers of iroh. They are slower than a direct way: texts come at once, large pictures take a moment.

The page for the phone comes from GitHub. There is nothing of yours on it: your chats go only between your computer and your phone.

### A relay of your own

If you have a server, you can run a [relay of your own](https://github.com/n0-computer/iroh/tree/main/iroh-relay). Enter its address in **Other devices**, under **Other ways**, before you add devices. Then nobody else is asked for anything on the way. The phone needs an address that begins with `https://`.

## With Tailscale instead

[Tailscale](https://tailscale.com) is a separate program by another company that joins your own devices into a private network. It is free for personal use. If you have it anyway, L-Ai can use it. It is quick for a phone too, because it needs no relay most of the time.

On the computer that has your chats, open **Settings**, then **Other devices**, then **Other ways**. The steps there check themselves off:

1. **Get Tailscale for this computer.** Install it from its own website.
2. **Sign in to Tailscale.** You sign in on its page, in your browser.
3. **Open L-Ai to your devices.** Click **Turn on**. The first time, Tailscale may ask for a yes on its page, and getting a certificate can take a minute.

On Linux, Tailscale may let only the administrator change this. L-Ai then shows a command to run once in a terminal:

```sh
sudo tailscale set --operator=$USER
```

Then get Tailscale on the other device and sign in with the same account. On an iPhone, scan the code that L-Ai shows there and add the page to the Home Screen. On a computer, click **Use the L-Ai on my other computer**, then **Through Tailscale instead**, and choose it from the list.

Only devices that are signed in to Tailscale as you get in. Tailscale tells L-Ai who is asking, and L-Ai turns everybody else away, also other people in your Tailscale network. L-Ai uses Tailscale Serve, which works only inside your own network, and never Tailscale Funnel, which would open it to everybody.

For the encrypted connection, Tailscale gets a certificate. Certificates are listed in public, so the name of your computer in Tailscale can be seen there. Nothing else can.

**Turn off** in the same place closes the door at once. Tailscale itself stays as it is.
