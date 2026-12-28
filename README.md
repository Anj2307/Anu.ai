# Anu.ai

A private, ChatGPT-style assistant built on FastAPI and LangGraph.

## Run it on Windows

Double-click `start.cmd`. The first time, it creates `.env` for your
[OpenRouter](https://openrouter.ai/keys) key and installs what it needs. Anu then opens
at <http://localhost:8000>. Python 3.12 is required.

On other systems:

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then add OPENROUTER_API_KEY
uvicorn --factory anu.app:create_app --port 8000
```

## What it does

- Streaming replies with stop, retry, edit, copy, feedback and read-aloud
- Replies keep going if you close the tab
- Chat search, pin, rename, archive, download, delete and share links
- Projects: chats that share files and instructions
- Library: every file in one place, plus saved prompts (type `/` to use one)
- Branch a chat from any reply
- Images, PDF, Word, Excel, PowerPoint, text and code files, plus a knowledge base for all
  chats. Scanned pages and photos are read by OCR on your own computer
- Makes documents, spreadsheets, web pages and code you can preview, edit and download as
  PDF, Word or Excel. Any reply can be downloaded too
- An arrow above each reply that shows how Anu got there: the model's reasoning and the
  tools it used. Shared links leave this out
- Reply styles, from professional to blunt or rude, set by a button or by asking in the chat
- Learning tools: quizzes, flashcards (with Anki export), flowcharts, a matching game and
  a word game, from any topic or from your own notes
- Daily review: flashcards and quiz mistakes come back after 1, 3, 7, 16 days and so on,
  just before you would forget them
- Creating images, free or with a paid OpenRouter model that can also change them
- Memory: facts you mention about yourself are kept for later chats. See, delete or switch
  this off in Settings. Passwords, card and ID numbers are never kept
- Web search (with a Tavily or SerpApi key) and an exact calculator
- Real pictures from the web when something is easier to understand when seen
- A line under each reply saying where it came from: web search, your files, live data or
  the model's own knowledge
- Second opinion: one button lets a different model check an answer for mistakes
- Privacy shield: phone numbers, emails, card, Aadhaar and PAN numbers and keys are swapped
  for stand-ins before your text goes to a model, and put back in the reply
- A likely next question in the message box: press Tab to use it
- Several models with automatic fallback, and your own OpenAI, Anthropic, Gemini or
  OpenRouter key
- Token use for today and this week: Settings > Usage, or type `/usage`
- Desktop notifications when a reply is ready or something you track has news
- Spoken replies: switch on the speaker button and Anu talks while it writes. Pick a
  voice in Settings; voices marked "online" send the text to the browser's maker
- Any language: Anu answers in the language and script you write in, Hinglish included
- Live stocks, weather and currency; with a SerpApi key, shop, hotel and flight prices
- News, train fares and page reading through web search (with a Tavily key)
- Tracking: "watch this price every hour and alert me if it drops below 25,000"
- Accounts with Google sign-in and password reset
- Dictation, light and dark themes, phone layout

Ordering and booking inside Anu, and MCP servers, are not finished. Part of that code is
here, in `anu/commerce/`, but it is switched off.

Stock prices come from an unofficial Yahoo Finance endpoint and weather from Open-Meteo's
free service. That is fine for personal use; switch to licensed sources before charging
for Anu.

## How it fits together

```
anu/
  app.py        starts the server
  config.py     settings, read from .env
  api/          HTTP routes, one file per topic: auth, signin, chats, files, keys, admin...
  agent/        the assistant: graph.py (LangGraph loop), llm.py, tools.py, runs.py,
                memory.py, styles.py, check.py (second opinion), budget.py (which tools a message needs)
  services/     files, ocr, search, documents, images, live data, flights, study,
                providers, usage, signin, worker
  core/         database, cache, rate limits, security, tracing, logbook
  commerce/     shopping, booking and MCP (unfinished, switched off)
  web/          index.html, css/, js/, vendor/
tests/          run with: pytest
```

- **Speed:** web searches are cached and identical requests share one lookup. Document
  indexes stay in memory.
- **Tokens:** each message is sent only with the tools it could need, long chats are
  summarised, and the start of the prompt stays the same so providers can cache it. Set
  `ANU_SAVE_TOKENS=false` to always send every tool.
- **Load:** a fixed number of replies run at once, a short queue waits behind them, and
  anything beyond that gets a clear "busy" message.
- **Locks:** each reply holds a database lease on its chat. It expires by itself if the
  process dies.
- **Security:** passwords are hashed with scrypt and only token hashes are stored.
  Writes from other sites are refused, a strict content policy blocks injected scripts,
  and file types are checked by content. A chat that has read a web page or file can
  only *suggest* memories, so hidden instructions cannot plant them.

## Google sign-in and forgotten passwords

**Google:** in the [Google Cloud console](https://console.cloud.google.com/apis/credentials)
create an OAuth client of type "Web application" with the redirect URI
`http://localhost:8000/api/auth/google/callback`. Put its ID and secret in `.env` as
`GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`, then restart. If the email already has an
account with a password, sign in with that and press Connect Google in Settings > Security.

**Forgot password:** links work once, for 30 minutes. With `SMTP_HOST`, `SMTP_USER` and
`SMTP_PASSWORD` set they are mailed. Without them, and only on your own computer, the link
is printed in the window where Anu runs.

On a server, set `ANU_PUBLIC_URL` to its address and use that in the redirect URI too.

## Your own model keys

Settings > Models takes a key for OpenAI, Anthropic, Gemini or OpenRouter. Replies then use
the model you pick there, and Anu says so if it has to fall back to the shared models. Keys
are stored encrypted, with a secret in `data/secret.key` or `ANU_SECRET_KEY`. Keep that
secret with your backups: without it, saved keys cannot be read.

## Admin page

`/admin` shows people, replies, tokens, tool use, errors and system health. It opens for the
first account, or for the addresses in `ANU_ADMIN_EMAILS`. It never shows chats, files,
memories or keys.

## Test flight booking

Put a Duffel **test** token (`DUFFEL_API_KEY=duffel_test_...`, from <https://duffel.com>)
in `.env` and restart. Ask for a flight, pick one on the card, type the passenger details
and press Confirm. No real ticket is issued. Only test tokens are accepted, the model can
search but never book, and passenger details are neither sent to it nor stored.

## Finding problems with LangSmith

Add `LANGSMITH_API_KEY` from <https://smith.langchain.com> to `.env` and restart. Every
reply then appears in the LangSmith project `anu` with its model calls, tool calls, times
and errors, grouped by chat. Failed tools are marked as errors, so you can filter for them.

This sends the chats of all users to LangSmith. Images, email addresses and Indian phone
numbers are removed first, but names, addresses and other text are not. Set
`LANGSMITH_HIDE_CONTENT=true` to send only timings, names and errors. Tell your users
before you switch it on for other people.

## Security

- Passwords and sessions are stored only as hashes. Very common passwords are refused.
- Settings shows recent sign-ins and wrong passwords, and can sign out other devices.
- Strict content policy, cross-site requests refused, rate limits and size limits.
- Text from web pages and documents is treated as information, and limits what Anu may
  then do by itself.
- The privacy shield (`core/privacy.py`) covers all text sent to models. It does not cover
  pictures or what a tool sends on, such as a web search. Each user can switch it off.
- LangSmith traces have keys, card, Aadhaar and PAN numbers, emails and phone numbers
  masked. `LANGSMITH_HIDE_CONTENT=true` leaves all text out.

## Running it for other people

Set `ANU_COOKIE_SECURE=true` and `ANU_PUBLIC_URL`, and serve it over HTTPS. Set `DATABASE_URL` to PostgreSQL and
`REDIS_URL` to Redis when you run more than one process. Behind a proxy, start uvicorn with
`--proxy-headers --forwarded-allow-ips=<proxy address>` so rate limits see real addresses.
Tables and new columns are added automatically at start. Back up the database first;
changes that alter existing columns need a migration tool.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```
