// Files as other assistants give them out, with invented chats.

const START = 1_741_000_000;

/** A chat as ChatGPT writes it down: [said] by the person and the assistant in turns. */
export function chatgpt(id, ...said) {
  const mapping = { root: { id: "root", message: null, parent: null, children: [] } };
  let parent = "root";
  said.forEach((text, n) => {
    const one = `m${n}`;
    const role = n % 2 ? "assistant" : "user";
    const message = {
      id: one,
      author: { role },
      create_time: START + n * 60,
      content: typeof text === "string" ? { content_type: "text", parts: [text] } : text.content,
      metadata: text.metadata ?? {},
      recipient: "all",
      weight: 1,
    };
    mapping[parent].children.push(one);
    mapping[one] = { id: one, message, parent, children: [] };
    parent = one;
  });
  const title = typeof said[0] === "string" ? said[0] : "A picture";
  return { id, title, create_time: START, update_time: START + 3600, mapping, current_node: parent };
}
