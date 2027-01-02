# Anu's prompts

Everything Anu tells a model is in this folder. To change how Anu behaves, edit a file, save
it and restart Anu. No code is needed.

| Folder | What it decides | When it is sent |
|---|---|---|
| `assistant/` | Who Anu is, how it talks, when it searches | with every message |
| `styles/` | Professional, friendly, rude and the other styles | when the user picks one |
| `ratings/` | What to do better after bad ratings | after two with the same reason |
| `tools/` | When and how to use each tool, one file per tool | when a message may need it |
| `makers/` | The Create and Learn menus: how much to make by default | when picked in the menu |
| `helpers/` | Chat titles, summaries, memory, second opinion | behind the scenes |
| `shared/` | Text used inside several prompts | with those prompts |

## Where to start

| To change | Edit |
|---|---|
| How human Anu sounds | `assistant/conversation.md` |
| How creative posts, messages and ideas are | `tools/make_post.md`, `tools/write_messages.md`, `tools/give_ideas.md` |
| Words that sound like an advert | `shared/plain_writing.md` |
| How good presentations are | `tools/make_slides.md` |
| How themes the user describes look | `tools/make_theme.md` |
| How good documents and reports look | `tools/create_artifact.md` |
| How rude "Rude and funny" is | `styles/rude.md` |
| The suggestion behind the Tab key | `assistant/follow_up.md` |

## How a file works

- The first line, `<!-- ... -->`, is a note for you. It says when the prompt is sent and is
  never sent itself.
- Lines may be wrapped anywhere: they are joined again. An empty line starts a paragraph,
  `- ` starts a list item, and a `\` at the end of a line forces a new line.
- `{{blanks}}` are filled in by the code. Keep them.
- `{{> shared/plain_writing}}` puts another file in that place.

## Writing a better prompt

1. Change one thing at a time. Ask the same five questions before and after, in a new chat.
2. Say what to do, not only what to avoid, and give one short example.
3. Keep it short. `assistant/` is paid for with every message, and small free models follow
   three clear rules better than ten.
4. Put the reason in the rule: "The user is waiting: search once" works better than "Search
   once".
5. Keep the words the notes tell you to keep, such as `<next>` or the JSON shape. The code
   looks for them.
6. Run `pytest tests/test_prompts.py`. It finds empty, missing and unused files.

Do not remove `assistant/safety.md`. It is what makes Anu ignore commands hidden in web pages
and files. Spending, booking and sending are also locked in the code, whatever a prompt says.

What each field of a tool means, such as "hashtags", is described next to that field in the
code, because the code checks it.
