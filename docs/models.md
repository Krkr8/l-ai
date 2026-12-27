# Models

The model does the thinking and writing. L-Ai has none of its own; you choose one. You can add as many as you like and choose for every chat, with the button at the bottom right of the message box.

What you choose there counts for that chat. To begin every new chat with it, open the same list and click **Use it for all new chats**. Scheduled messages without a model of their own use that one too.

## Which one?

A model on your own computer costs nothing, works without the internet, and your chats stay with you. A model in a cloud is cleverer and faster on most computers, but everything in that chat is sent to a company.

If you have no model yet, L-Ai looks at your graphics card, memory and free disk space and suggests one of these:

| Model       | Download | Runs fast on a graphics card with | Runs on the processor with |
| ----------- | -------- | --------------------------------- | -------------------------- |
| Qwen3.5 2B  | 1.9 GB   | 4 GB                              | 8 GB of memory             |
| Qwen3.5 4B  | 3.4 GB   | 6 GB                              | 12 GB of memory            |
| Gemma 4 E4B | 5.2 GB   | 6 GB                              | 12 GB of memory            |
| Qwen3.5 9B  | 6.6 GB   | 8 GB                              | not suggested, too slow    |
| Gemma 4 26B | 15.4 GB  | 16 GB                             | not suggested, too slow    |

Larger ones usually answer better. Qwen is made by Alibaba Cloud and Gemma by Google, all of them under the Apache 2.0 licence, and they can look at pictures. Qwen3.5 4B is the smallest one that works well with connectors. Gemma 4 26B only just fits on a card with 16 GB, so L-Ai suggests it from about 20 GB on.

## A model file

Choose **A model file** if you have a GGUF file, then pick it from the list, or type its path and click **Open**. L-Ai uses it where it is and never copies or deletes it. If the model came in several files, choose the first one, with `00001` in its name. If a file with `mmproj` in its name lies beside it, the model can see pictures.

To run the file, L-Ai uses [llama.cpp](https://github.com/ggml-org/llama.cpp), which it fetches once from GitHub. It checks that the download is exactly the expected one.

Under **Settings**, then **Models**, below **AI on this computer**, you find:

- **Pause AI**: frees the graphics card and memory at once, for example for a game.
- **Free the memory when unused for**: 15 minutes at first.
- **Room for a chat**: how much of a long chat the model can hold at once. When a chat gets longer, L-Ai sums up its older part for the model. **Best choice** gives about 50 pages, and up to 200 when a graphics card has the memory for it. With less than 12 GB of memory it is about 25. More takes more memory, and on a computer without a strong graphics card, the model needs minutes to read a long chat. Ollama and LM Studio get what you choose here too, when they load a model.
- **Runs on**: **Best choice** uses Vulkan, which works with nearly every graphics card. CUDA can be faster on NVIDIA cards but needs a download of up to 840 MB.

Below that, **What L-Ai uses right now** shows the memory, the graphics memory and the work of the graphics card that L-Ai takes, together with the model it runs. Other programs aren't counted. On a phone or another computer, you see it for the computer that L-Ai runs on.

## Ollama and LM Studio

Start the program, then choose its name. In LM Studio, also switch on its server under **Developer**. L-Ai shows the models that are there. When LM Studio is set to answer only with a key, L-Ai asks you for it.

Ollama can pass some models on to its own cloud. L-Ai marks those like every other cloud model.

## Another address

Any server that speaks like OpenAI's works, such as `llama-server` or vLLM. Give the address with its `/v1`, for example `http://localhost:8080/v1`. A server on another computer is marked as leaving this computer.

## In a cloud

You need a key from the provider: OpenAI, Anthropic, Google, DeepSeek or OpenRouter. The link beside the field leads to the page where you make one. The provider may charge you for every message.

L-Ai tells you once what a cloud model receives. After that, a line above the message box says where the chat goes. Your main file isn't sent, unless you switch on **Send it to cloud models too** in the main file.

Models that think before they answer do so by themselves, and what they thought is shown above the reply. To get answers sooner, switch off **Think longer** in the list of models. Some models always think a little.

OpenAI is asked not to keep your chats: L-Ai sends each message with `store: false`. What each provider does with your messages stands in its own terms.

Keys are kept encrypted: by your Windows account, or by the keyring of your Linux desktop. If there is no keyring, L-Ai asks before it keeps a key in a file that only your account can open.

## What a reply took

The **i** below a reply opens its **Details**: the model, how many tokens it read and wrote, and for a model on your own computer or network how fast it wrote. OpenRouter also says what the reply cost; the other providers don't, and L-Ai doesn't guess. A token is a piece of a word: 100 of them are about 75 English words.

## What a model can't do

- **Pictures:** L-Ai tells you when the chosen model can't see them.
- **Connectors:** some models can't use tools. L-Ai says so below the reply.
- **Length:** every model can read only so much at once. When a chat gets longer, L-Ai sums up its older part for the model. Your chat stays complete. For models on your computer, you can change it with **Room for a chat**.
