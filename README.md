# Anu.ai

An AI assistant that keeps your private details from the model, built on FastAPI and
LangGraph. Run it for yourself, your team or your customers.

![A reply in Anu: what was hidden from the model, and a second model's check](anu/web/img/reply.webp)

To show it to someone, open <http://localhost:8000/welcome>: a product page with a live
demo of the privacy shield.

## Run it on Windows

Double-click `start.cmd`. The first time, it creates `.env` for your
[OpenRouter](https://openrouter.ai/keys) key and installs what it needs. Anu then opens
at <http://localhost:8000>. Python 3.12 is required.

On other systems:

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then add OPENROUTER_API_KEY
uvicorn --factory anu.app:create_app --host localhost --port 8000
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
- Create menu: Instagram posts and carousels in six looks, words on your own photo, WhatsApp
  messages, emails and fresh ideas. You change, save and send them; Anu never posts for you
- Presentations: slides with charts, tables, big numbers and speaker notes. Edit them on the
  page, present full screen, or download a PowerPoint file in which everything stays editable
- Creating images, free or with a paid OpenRouter model that can also change them
- Seasons: snow in winter, petals in spring, rain in the monsoon and leaves in autumn on the
  home page, for where you live. Or describe a look in your own words and Anu makes the theme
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
- Accounts with Google sign-in, password reset and two-step sign-in
- Download all your data, or delete your account
- Installs as an app on a phone or computer: Settings > General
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
  api/          HTTP routes, one file per topic: auth, twostep, chats, files, keys, admin...
  agent/        the assistant: graph.py (LangGraph loop), llm.py, tools.py, runs.py,
                memory.py, styles.py, check.py (second opinion), budget.py (which tools a message needs)
  prompts/      every prompt as a text file, to edit without code: see its README
  services/     files, ocr, search, documents, images, live data, flights, study, create,
                providers, usage, plans, signin, worker
  core/         database, cache, rate limits, security, privacy, totp, tracing
  commerce/     shopping, booking and MCP (unfinished, switched off)
  web/          index.html, welcome.html, admin.html, css/, js/, img/, vendor/
tests/          run with: pytest
```

- **Speed:** the quickest free models go first and think only briefly (`ANU_REASONING`), and
  Anu moves on after 15 seconds without an answer. Web searches are cached and identical requests share one lookup. Document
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

## Changing how Anu behaves

Every prompt is a text file in [anu/prompts](anu/prompts): how Anu talks, its styles, when it
uses each tool and how it writes posts and reports. Edit one and restart Anu. The README in
that folder says what each file does and how to write a better one.

## Plans

`ANU_PLANS=Free:50000,Plus:300000,Pro:0` gives each person a number of tokens a day; 0 has
no limit. New people get the first plan, and you give someone another at `/admin`. Days
start at midnight, India time. Replies from a person's own key do not count, and tracking
waits until tokens are back. Anu does not take payments itself.

Token numbers come from the model provider with each reply. A reply that is stopped or
breaks off is not counted, as its numbers never arrive, so a person can go slightly over.

## Admin page

`/admin` shows people, replies, tokens, tool use, errors and system health. It opens for the
first account, or for the addresses in `ANU_ADMIN_EMAILS`. It never shows chats, files,
memories or keys. There you also change plans, and suspend people: that signs them out at
once and stops their tracking.

![The admin page with example data](anu/web/img/admin.webp)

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
- Two-step sign-in with any authenticator app, and recovery codes that work once each. A
  password reset does not skip it. Google sign-in relies on Google's own protection.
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

### Before you charge for it

- Set `ANU_ADMIN_EMAILS`. Without it the oldest account is the owner, so deleting that
  account would make the next person the owner.
- Set `ANU_PLANS`, or one person can use up your model account.
- Free models are slow and have daily limits, and some providers may keep what they are
  sent. Use a paid model and read its data terms.
- Replace the sources that are for personal use only: Yahoo Finance for stocks, and the
  free services of Open-Meteo and Pollinations. Check the terms of SerpApi for your use,
  above all for showing pictures found on the web.
- Write a privacy policy and terms of use. `/welcome` lists what goes where, as a start.
- Back up the database, `data/` and above all `data/secret.key`.
- The licence is MIT: others may use and sell this code too. Choose another licence for
  later versions if you do not want that.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```
