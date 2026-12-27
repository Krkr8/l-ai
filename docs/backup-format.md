# The L-Ai backup format, versions 1 and 2

An L-Ai backup is one ZIP file. This page describes everything in it, so that you can read a backup with your own
program, or write one, for example to bring chats over from another app. Nothing here depends on how L-Ai works inside.

Settings → Chats and backup makes a backup and restores one. Restoring only adds: nothing that is already in L-Ai is changed or
deleted, so the same backup can be restored twice, and a backup can be restored next to chats that are there already.

## What is never in a backup

Keys for models, sign-ins and tokens for connectors, the link of a calendar, the password for backups, the password for other devices and the devices that
are connected are never part of a backup.
After restoring, enter keys again and sign in to connectors again. A backup also leaves out what belongs to one
computer only: the folders L-Ai uses, the shortcut, whether L-Ai starts with the computer, which of its own tools are switched on, whether the main file
may go to cloud models, and the models themselves.

## With a password

When a password for backups is set, the ZIP file is locked as a whole, in the format [age, version 1](https://age-encryption.org/v1),
for a passphrase. Its name then ends in `.zip.age`. Nothing in this format is made by L-Ai: other programs open such a
file too, for example [age](https://github.com/FiloSottile/age), which asks for the password:

```sh
age --decrypt -o backup.zip "L-Ai backup 2026-12-26 21.00.zip.age"
```

What comes out is the ZIP file that the rest of this page describes. A converter can lock what it writes in the same
way, with `age --encrypt --passphrase`. The password is used in UTF-8 and in the Unicode form NFC. The work factor may
be at most 21, and the file isn't in the ASCII form (`--armor`).

Without the password, nothing in the file can be read, and nobody can bring the password back.

## The files inside

| Name                    | Needed | What it is                                                                               |
| ----------------------- | ------ | ---------------------------------------------------------------------------------------- |
| `backup.json`           | yes    | Says that this is an L-Ai backup, and of which version                                   |
| `chats/<anything>.json` | no     | One chat in each file. The name of the file doesn't matter, only that it ends in `.json` |
| `main.md`               | no     | The main file, as Markdown text                                                          |
| `settings.json`         | no     | Settings that belong to the person                                                       |
| `projects.json`         | no     | A list of projects                                                                       |
| `connectors.json`       | no     | A list of connectors, without their sign-ins                                             |
| `scheduled.json`        | no     | A list of scheduled messages                                                             |
| `reminders.json`        | no     | A list of reminders that lie ahead                                                       |
| `prompts.json`          | no     | A list of saved prompts                                                                  |
| `files.json`            | no     | A list of the files that were added to messages                                          |
| `files/<sha256>`        | no     | The content of each file, named by the SHA-256 of its content, in lowercase hexadecimal  |

Other files in the ZIP are ignored. A name may be in the ZIP only once, and nothing may be locked with a password.
All text files are UTF-8; a byte order mark is allowed. Files may be stored or compressed with Deflate.

The smallest backup that restores is a ZIP with only `backup.json`. A converter for chats usually writes
`backup.json` and one file in `chats/` for each chat.

## General rules

- **JSON** is plain JSON as in RFC 8259. Every object may have more keys than listed here; they are ignored.
- **Optional** keys may be left out or be `null`. Then the default applies.
- **Ids** are texts of 1 to 64 letters from `A`-`Z`, `a`-`z`, `0`-`9`, `-` and `_`. Each chat, message, project,
  connector, scheduled message and file has an id that is unique among its kind in the whole backup. Restoring
  uses ids to tell what is there already, so give the same thing the same id when you convert it twice.
- **Times** are numbers of seconds since 1970-01-01 00:00 UTC, as in Unix time. Fractions are allowed. They are
  between 0 and 4102444800 (the year 2100).
- **Texts** may hold any Unicode letters, but no unpaired surrogates (`"\ud800"` alone is refused).
- **Models** are named `<source>/<model>`, for example `ollama/qwen3:8b`. A model that the computer restoring the
  backup doesn't have is left out, and the chat or project then uses the model chosen for new chats.

If anything doesn't follow these rules, nothing at all is restored, and L-Ai shows where the first mistake is, for
example `chats/a.json.messages[3].parts[0].kind: must be one of text, file`.

## backup.json

```json
{
  "format": "l-ai-backup",
  "version": 1,
  "made_at": 1766300000,
  "made_by": "L-Ai 0.3.0"
}
```

| Key       | Needed | Value                                                                                   |
| --------- | ------ | --------------------------------------------------------------------------------------- |
| `format`  | yes    | Always `"l-ai-backup"`                                                                  |
| `version` | yes    | `1` or `2`, see below. With a higher number it is refused with a request to update L-Ai |
| `made_at` | no     | When it was made. Shown before restoring                                                |
| `made_by` | no     | Which program made it, up to 100 letters. Shown before restoring                        |
| `counts`  | no     | How many of each kind it holds. Only for reading; restoring counts by itself            |

Version 2 differs from version 1 in two things: the `type` of a file may also be that of an Office file or an e-book,
and a reply may have `file` parts. L-Ai reads it since 0.5.0, and writes `2` only when the backup has one of these.

## chats/*.json

One chat:

```json
{
  "id": "old-chat-1",
  "title": "Planting beans",
  "created": 1700000000,
  "messages": [
    {
      "id": "m1",
      "role": "person",
      "parts": [{ "kind": "text", "text": "When do I plant beans?" }]
    },
    {
      "id": "m2",
      "role": "assistant",
      "model": "elsewhere/big",
      "parts": [{ "kind": "text", "text": "After the last **frost**." }]
    }
  ]
}
```

| Key        | Needed | Value                                                                                                                                          |
| ---------- | ------ | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| `id`       | yes    | The id of the chat                                                                                                                             |
| `messages` | yes    | The list of messages, at most 100000. See below. The list may be empty                                                                         |
| `title`    | no     | Up to 300 letters. Default: none, and L-Ai shows "New chat"                                                                                    |
| `created`  | no     | Default: the moment of restoring                                                                                                               |
| `updated`  | no     | When something last happened in it. It decides the order in the list of chats. Default: the time of the last message                           |
| `project`  | no     | The id of a project in `projects.json`, or of one that is in L-Ai already. Otherwise the chat belongs to no project                            |
| `model`    | no     | The model for new replies in this chat                                                                                                         |
| `think`    | no     | `true` or `false`: whether the model thinks first. Default: as usual for the model                                                             |
| `pinned`   | no     | `true` pins the chat at the top. Default `false`                                                                                               |
| `archived` | no     | `true` keeps the chat out of the list, but findable. Default `false`                                                                           |
| `today`    | no     | `true` for the chat that collects scheduled messages. There is only one; when L-Ai has one already, this becomes a usual chat. Default `false` |

### Messages

A chat is a tree: every message has a parent, the message it answers, and a message can have more than one version.
Versions are messages with the same parent. Exactly one version is shown at a time, and what follows it is what was
said after that version.

| Key        | Needed | Value                                                                                                                                                                                                                               |
| ---------- | ------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `id`       | yes    | The id of the message                                                                                                                                                                                                               |
| `role`     | yes    | `"person"` for what the person wrote, `"assistant"` for a reply                                                                                                                                                                     |
| `parts`    | yes    | What the message is made of, in order. See below. At most 2000                                                                                                                                                                      |
| `parent`   | no     | The id of the message it follows, or `null` for the first one. **When the key is left out**, the parent is the message before it in the list (and `null` for the first message). So a chat without versions needs no parents at all |
| `shown`    | no     | Whether this version is the one shown. Default `true`. Of the versions with the same parent at most one may be shown; when none is, the newest one is                                                                               |
| `created`  | no     | When it was written. Default: one thousandth of a second after the message before it in the list, or after the chat was created. Versions are ordered by this time                                                                  |
| `finished` | no     | When the reply was finished. Default: `created`                                                                                                                                                                                     |
| `state`    | no     | `"done"` (default), `"stopped"` (the person stopped it), `"failed"`, or `"interrupted"`. `"writing"` becomes `"interrupted"` and `"waiting"` becomes `"done"`                                                                       |
| `problem`  | no     | For a failed reply: `{"kind": "...", "detail": "..."}`. `kind` is up to 100 letters, such as `"unreachable"` or `"wrong_key"`; unknown kinds are shown as a general problem. `detail` is up to 2000 letters                         |
| `model`    | no     | The model that wrote a reply, as a name only. It is shown with the reply, even if that model isn't there                                                                                                                            |
| `private`  | no     | Only for replies: `true` means the reply used something that must stay on this computer, and it is never sent to a model in the cloud. Default `false`. L-Ai also marks every reply after such a reply in the same branch           |
| `usage`    | no     | Only for replies: what it took, as `{"read": tokens, "written": tokens, "seconds": s, "cost": dollars}`. Every key may be missing                                                                                                   |

A parent has to come before its children in the list, or be a message of the same chat that is in L-Ai already.

### Parts

Every part has a `kind`, a `text` (default `""`, at most 4000000 letters) and for some kinds `data`. What the person
wrote may only have `quote`, `text` and `file` parts. A reply may have all others, but not `quote`.

| Kind         | Who    | What it is                                                                                                             | `data`                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| ------------ | ------ | ---------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `text`       | both   | Text, in Markdown                                                                                                      | none                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `file`       | both   | A file that went along with the message. `text` is ignored; the name comes from `files.json`                           | `{"id": "<id in files.json>"}`                                                                                                                                                                                                                                                                                                                                                                                                                |
| `quote`      | person | A passage that the message answers to. `text` is its words. What the person wrote about it is the `text` part after it | `{"message": "<id of the message it is from>"}`. A cloud gets the words only if it may see that message                                                                                                                                                                                                                                                                                                                                       |
| `thought`    | reply  | What the model thought before it answered, in Markdown. Shown folded                                                   | none                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `step`       | reply  | Something L-Ai did on the way                                                                                          | `{"what": w}` with `w` one of `summing_up`, `fetching_program`, `starting_model`, `checking`                                                                                                                                                                                                                                                                                                                                                  |
| `note`       | reply  | A note from L-Ai below the reply                                                                                       | `{"what": w}` with `w` one of `main_in_part`, `file_in_part` (and `"percent"`, 0 to 100), `cant_see` (and `"name"`), `no_tools`, `nothing_changed`, `left_out`, `too_long_to_finish`, `in_circles`, `began_again`, `not_looked`, `found_nothing`, `seen_in_part`, `waits`, `is_off`, `not_here` (and `"name"`), `counted` (and `"name"` and `"count"`), or `switched_off`, `out_of_reach`, `from_before` (and `"name"` and `"since"`, a time) |
| `suggestion` | reply  | A line the assistant suggested for the main file. `text` is the line, 1 to 2000 letters                                | `{"heading": "Heading or null", "state": "open" \| "added" \| "declined"}`                                                                                                                                                                                                                                                                                                                                                                    |
| `action`     | reply  | Something that was looked up or changed with a connector. `text` is the answer of the connector                        | See below                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `scheduled`  | reply  | Only as the first part: the reply is a scheduled message                                                               | `{"scheduled": id, "name": "...", "slot": "2026-03-29T07:30" or null, "day": "2026-03-29"}`                                                                                                                                                                                                                                                                                                                                                   |
| `facts`      | reply  | Only in a reply that begins with `scheduled`: what was found, put together. `text` is the same as plain text           | See below                                                                                                                                                                                                                                                                                                                                                                                                                                     |

Pictures that a connector sent aren't in a backup. Where they were, `text` says `[Picture 1]`.

`data` of an `action`:

| Key         | Needed | Value                                                                                                                                         |
| ----------- | ------ | --------------------------------------------------------------------------------------------------------------------------------------------- |
| `connector` | yes    | The id of the connector                                                                                                                       |
| `tool`      | yes    | The name of the tool, up to 200 letters                                                                                                       |
| `where`     | no     | The name of the connector, up to 80 letters                                                                                                   |
| `title`     | no     | The title of the tool, up to 300 letters                                                                                                      |
| `changes`   | no     | `true` when the tool changes something. Default `false`                                                                                       |
| `input`     | no     | An object with exactly what was sent, at most 20000 bytes as JSON                                                                             |
| `state`     | yes    | `done`, `refused`, `unsure`, `not_sent`, `no`, `dropped` or `stopped`. `asking` and `running` become `dropped`: nothing waits after restoring |
| `meant`     | no     | What some numbers in `input` stand for: an object of texts                                                                                    |
| `problem`   | no     | Why it didn't work, up to 40 letters, such as `unreachable`                                                                                   |

`data` of `facts`: `{"groups": [...], "ahead": 0, "why": "", "looked": true, "texts": [...], "trouble": [...]}`.
`groups` holds up to 5 objects `{"what": "overdue" | "today" | "next" | "undated" | "done", "count": n, "entries": [...]}`
with up to 500 entries `{"title": "...", "from": "connector name", "time": "07:30" or null, "day": "2026-03-29" or null}`.
`ahead` is how many days after the day itself were looked at, 0 to 366. `texts` holds up to 50 `{"from": "...", "text": "..."}` and `trouble` up to 50
`{"from": "...", "problem": "..."}`.

## main.md

The main file, as it is. When the main file in L-Ai is still the empty outline, the one from the backup takes its
place. When both have something in them, the person chooses; the one not chosen stays among the earlier versions of
the main file, where it can be brought back. Up to 2000000 bytes.

## settings.json

An object with any of these keys. Values that L-Ai doesn't know make the backup refused. A setting is taken over only
when nobody has chosen it in this L-Ai yet; what was chosen here stays.

| Key              | Value                                                                                         |
| ---------------- | --------------------------------------------------------------------------------------------- |
| `name`           | The name of the assistant, 1 to 40 letters                                                    |
| `language`       | `"system"`, `"en"`, `"de"` or `"ar"`                                                          |
| `style`          | `"graphite"`, `"onyx"`, `"emerald"`, `"burgundy"`, `"petrol"` or `"cognac"`                   |
| `mode`           | `"system"`, `"light"` or `"dark"`                                                             |
| `notify`         | `true` or `false`: whether scheduled messages show up on the desktop                          |
| `rest_after`     | Minutes until a model that isn't used leaves the memory: `0` (never), `5`, `15`, `30` or `60` |
| `weekly_backups` | `true` or `false`: whether a backup is made every week                                        |
| `welcomed`       | `true` skips the welcome. `false` is ignored                                                  |

## projects.json

A list of objects:

| Key                  | Needed | Value                                                                                                    |
| -------------------- | ------ | -------------------------------------------------------------------------------------------------------- |
| `id`                 | yes    | The id of the project                                                                                    |
| `name`               | yes    | 1 to 80 letters                                                                                          |
| `instructions`       | no     | What every chat of the project should know, up to 1000000 letters                                        |
| `model`              | no     | The model of new chats in the project                                                                    |
| `connectors`         | no     | A list of ids of connectors in `connectors.json` that the project may use. `null` (default): all of them |
| `files`              | no     | A list of ids of files in `files.json`, up to 20. Each needs a `text`                                    |
| `created`, `updated` | no     | Times                                                                                                    |

A project whose id is in L-Ai already stays as it is; if it was deleted, it comes back. Files that it doesn't have yet are added to it, up to 20 in all.

## connectors.json

The connectors that come with L-Ai aren't in this list. Where projects, scheduled messages and chats name them, their ids
are `l-ai-web`, `l-ai-files` and `l-ai-computer`.

A list of objects:

| Key          | Needed | Value                                                                                                        |
| ------------ | ------ | ------------------------------------------------------------------------------------------------------------ |
| `id`         | yes    | The id of the connector                                                                                      |
| `name`       | yes    | 1 to 40 letters. When the name is taken, a number is added                                                   |
| `address`    | yes    | The address of the MCP server: `https://...`, or `http://` only for this computer (`localhost`, `127.0.0.1`) |
| `enabled`    | no     | Default `true`                                                                                               |
| `local_only` | no     | `true`: what it says never reaches a model in the cloud. Default `false`                                     |
| `only_asked` | no     | `true`: it looks things up only when asked to. Default `false`                                               |
| `client_id`  | no     | A client ID that was entered by hand, for servers that know their clients. Not a secret                      |
| `created`    | no     | A time                                                                                                       |

A connector with an address that L-Ai has already is not added again; projects and scheduled messages then use the
one that is there. A restored connector has no sign-in and no tools: L-Ai asks the server for its tools, and the
person looks through them before any is used.

## scheduled.json

A list of scheduled messages. At most 30 can be in L-Ai; more are left out.

| Key       | Needed | Value                                                                                                                                |
| --------- | ------ | ------------------------------------------------------------------------------------------------------------------------------------ |
| `id`      | yes    | Its id                                                                                                                               |
| `name`    | yes    | 1 to 60 letters                                                                                                                      |
| `days`    | yes    | A list of days: `0` is Monday, `6` is Sunday                                                                                         |
| `time`    | yes    | `"07:30"`, by the clock of the computer                                                                                              |
| `wish`    | no     | What the message should say, in the words of the person, up to 2000 letters                                                          |
| `lookups` | no     | Up to 10 objects `{"connector": id, "name": "...", "tool": "..." or null, "values": {...} or null}`. Without a tool L-Ai chooses one |
| `ahead`   | no     | How many days after the day itself count: `0`, `1` or `7`. Default `0`                                                               |
| `useful`  | no     | Hours in which it still makes sense after the computer was off: `1`, `3`, `6`, `12`, `24` or `72`. Default `6`                       |
| `model`   | no     | The model that writes it. Default: the one for new chats                                                                             |
| `enabled` | no     | Default `true`                                                                                                                       |
| `example` | no     | Which of L-Ai's examples it was made from, up to 40 letters                                                                          |
| `created` | no     | A time                                                                                                                               |

Nothing from before the moment of restoring is sent.

## reminders.json

A list of the reminders that lie ahead. At most 200 can be in L-Ai; more are left out.

| Key       | Needed | Value                                                                           |
| --------- | ------ | ------------------------------------------------------------------------------- |
| `text`    | yes    | What to be reminded of, 1 to 300 letters                                        |
| `at`      | yes    | When, such as `"2026-03-29T07:30"`, on the clock of the computer                |
| `again`   | no     | `""` (default) for once, or `"day"`, `"weekday"` (Monday to Friday) or `"week"` |
| `chat`    | no     | The id of the chat it was set in, or `null`                                     |
| `created` | no     | A time                                                                          |

One that is over by now is left out; one that comes again and again goes on from now. The same reminder isn't added
twice. L-Ai reads this list since 0.3.0; older versions ignore it.

## prompts.json

A list of the saved prompts. At most 200 can be in L-Ai; more are left out.

| Key       | Needed | Value                                                  |
| --------- | ------ | ------------------------------------------------------ |
| `name`    | yes    | What it is found by, 1 to 60 letters                   |
| `text`    | yes    | What it puts into the message box, 1 to 20,000 letters |
| `created` | no     | A time                                                 |

One with the same name and the same text isn't added twice. L-Ai reads this list since 0.5.0; older versions ignore it.

## files.json and files/

A list of files that went along with messages:

| Key       | Needed | Value                                                                                                                                                                                                                        |
| --------- | ------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `id`      | yes    | The id that `file` parts use                                                                                                                                                                                                 |
| `name`    | yes    | The name of the file, 1 to 200 letters                                                                                                                                                                                       |
| `type`    | yes    | `"text/plain"`, `"application/pdf"`, `"image/png"` or `"image/jpeg"`, and in version 2 also one of those below                                                                                                               |
| `size`    | yes    | Its size in bytes, 1 to 100000000. It has to be the size of `files/<sha256>`                                                                                                                                                 |
| `sha256`  | yes    | The SHA-256 of its content, 64 letters `0`-`9` and `a`-`f`. The content is in `files/<sha256>`                                                                                                                               |
| `text`    | no     | What a model reads: the text of the file, for a PDF with `[Page 1]` before each page. Up to 20000000 letters. Without it, a model reads nothing of the file                                                                  |
| `about`   | no     | For pictures `{"width": w, "height": h}`. For PDFs `{"pages": n, "pictures": [sha256, ...], "read": n}`: pictures of pages that have no text, each also in `files/`, and `read` only when fewer pages than `pages` were read |
| `created` | no     | A time                                                                                                                                                                                                                       |

The types of version 2 are `"application/epub+zip"`; `"application/vnd.openxmlformats-officedocument."` with
`wordprocessingml.document`, `spreadsheetml.sheet` or `presentationml.presentation`; and
`"application/vnd.oasis.opendocument."` with `text`, `spreadsheet` or `presentation`.

Every file named in `files.json` must be in `files/`, with exactly that content. The same content is kept once.

## An example to start from

A converter that brings a list of conversations over needs only this. Each conversation becomes one file in `chats/`:

```python
import json, zipfile

def backup(conversations, path):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as box:
        box.writestr("backup.json", json.dumps({"format": "l-ai-backup", "version": 1, "made_by": "My converter"}))
        for number, talk in enumerate(conversations):
            messages = [
                {"id": f"c{number}-m{place}", "role": "person" if said["from"] == "me" else "assistant",
                 "created": said["time"], "parts": [{"kind": "text", "text": said["text"]}]}
                for place, said in enumerate(talk["messages"])
            ]
            chat = {"id": f"c{number}", "title": talk["title"], "created": talk["time"], "messages": messages}
            box.writestr(f"chats/c{number}.json", json.dumps(chat, ensure_ascii=False))
```
