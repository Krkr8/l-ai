# Main file and projects

## The main file

What you write in the main file goes along with every chat: who you are, how you like to be answered, what you are working on. Open it with **Main file** in the sidebar and write. It saves by itself.

It is a plain Markdown file, and it is yours. Its place is written at the bottom of the page:

| System  | File                               |
| ------- | ---------------------------------- |
| Windows | `%LOCALAPPDATA%\L-Ai Data\main.md` |
| Linux   | `~/.local/share/l-ai/main.md`      |

You can edit it in any other program. L-Ai sees the change within a second or two, and every new message uses it.

An example:

```markdown
# About me

I am a gardener and I live by the sea. Answer briefly, and in metric units.

## What I am working on

- A balcony with vegetables that need little water
- Learning the guitar, as a complete beginner
```

### Keep it short

A model can read only so much at once, and the main file takes a part of that in every chat. The page shows how much. A page or two is plenty. If the file is too long for a model, only a part of it is used, and the reply says so.

### What the assistant may do with it

The assistant never writes in the main file on its own. When you tell it something worth remembering, it may suggest a line. You see the line and where it comes from, and it goes in only when you click **Add**.

You can also click **Add to main file** below any message, change the words and pick the place. If you mark a part of the message first, only that part is taken.

### Earlier versions

**Earlier versions** shows what the file looked like before, and what changed it: you, another program, or a suggestion. The last 200 versions are kept. **Go back to this version** brings one back, and the one you had stays in the list.

If the file is changed in two places at the same moment, L-Ai asks which one to go on with. The other one is kept here too.

### Models in a cloud

The main file isn't sent to models in a cloud. If you want that, switch on **Send it to cloud models too** on the page of the main file.

## Projects

A project keeps chats together and gives them the same instructions. Click the plus beside **Projects** in the sidebar and give it a name.

A project has:

- **Instructions**: what every chat in it should know or do, for example "We plan a balcony garden. It faces north and gets three hours of sun." They are used in addition to the main file. If the model runs in a cloud, they are sent to it.
- **Files**: what every chat in it can use, such as notes, a price list or a contract as a PDF. Add up to 20 with **Add files**, or drop them there.
- **A model**, if this project should use another one than the rest.
- **Connectors**: which ones its chats may use.

To move a chat into a project, open the menu of the chat in the sidebar and choose **Move to project**.

When you delete a project, its chats stay.

### Files of a project

The text of the files goes along with every message in the project. If the model runs in a cloud, it is sent there too, and a long file costs more with each message.

A model can read only so much at once, so a quarter of that is the most that the files take, and never more than about 100 pages. Small files are used whole. Of longer ones, the model gets the beginning and the parts that fit the first question of the chat, and the reply says so. When a later question is about another part, that part comes along with it.

Files without text, such as pictures and scanned pages, can't belong to a project. Attach them to a message instead.

## Search

Press **Ctrl K** to search in the names of chats and projects, in all messages, in files and in the main file. The same box finds actions, such as a new chat or another style.

Files are found by what they say, up to about a thousand pages of each. Pictures and scanned pages are found by their names.
