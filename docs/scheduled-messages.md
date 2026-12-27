# Scheduled messages

L-Ai can write to you by itself at a time you choose, for example every morning with what is due today. Such messages look things up; they never change anything.

They are collected in the chat **Today**, at the top of the sidebar. You can ask about them there like in any other chat.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/today-dark.png">
  <img alt="The chat Today with an evening message: what is still open today and what comes tomorrow, and below that the same as a list" src="images/today-light.png">
</picture>

## Switch one on

1. [Add a connector](connectors.md) that knows what is due, such as a task list or a calendar.
2. Open **Settings**, then **Assistant**, and go to **Scheduled messages**.
3. Switch on **Morning**, **Evening** or **The week ahead**. They are off at first.

To change one, click it. For one of your own, click **New scheduled message**. You choose:

- **What should it tell you?** In your own words, such as "What is on today, and what is overdue".
- **Days** and **time**.
- **Where it looks**: the connectors. L-Ai picks the tool that shows what is due. You can choose another one and the values it gets.
- **Days it should cover**: only that day, the day after too, or the next seven days.
- **If the computer was off**: how late the message may still arrive.

**Save and send one now** shows at once what it will look like.

## L-Ai has to be running

At the chosen time, L-Ai has to be running and the computer has to be awake. The window can be closed, if **Keep running when the window is closed** is on. It is also handy to switch on **Start with the computer**. Both are under **On this desktop**.

If the computer was off or asleep, the message comes later, and says so. If too much time has passed, it is skipped.

## Why you can trust the list

**Morning**, **Evening** and **The week ahead** are written by the app itself, without a model. So they say exactly what was looked up, arrive at once, and also come while AI is paused. A model reads along only when a connector answers with a text that is no list, such as a web page.

When you ask for something in your own words, a model writes the sentences above the list. Code does the rest: it looks things up, sorts them by day and writes the list. The model's sentences are checked too. Only those stay that name something on the list, count it, or greet you. If what is left isn't the whole answer, L-Ai writes the message itself.

If you ask about tomorrow or the week, the message covers those days, even when **Days it should cover** says less. If you ask how many things there are this month or in all, L-Ai counts them itself and says up to which day it looked. If you name a day, such as Friday or the 25th, it answers for that day first. When something you asked for can't be told from a list of what is due, such as when a shop closes, a grey line below the message says that it may not answer everything. The weather or the news can only come from a connector that knows them. Without one, the message says so instead of guessing. For a joke or a poem the model writes freely, but it doesn't see your list, and L-Ai adds the facts below.

While AI is paused, or when no model is there, you get the list alone.

If a connector can't be reached, L-Ai tries again a few times. Then the message says what is missing. **Try again** under a message looks everything up once more. If that finds less than before, the message stays as it was, with a line that says so.

A message that looks nowhere, because you switched it on before adding a connector, can't know what is due. It says so, and **Choose where it looks** opens its settings.

## Notifications

With **Tell me on the desktop**, a quiet notification appears when a message has arrived and L-Ai isn't in front.

## With a cloud model

If a connector is set to **Only with local models** and the chosen model runs in a cloud, the model gets nothing from that connector. You get the plain list instead.
