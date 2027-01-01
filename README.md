# claude-usage-page

[![Tests](https://github.com/rzhang569/claude-usage-page/actions/workflows/test.yml/badge.svg)](https://github.com/rzhang569/claude-usage-page/actions/workflows/test.yml)

The Claude desktop app used to show a usage card on the Code tab's new-session screen: sessions, messages, tokens, a day heatmap and a per-model breakdown. It was removed in Desktop v2.42304.0 (October 2026; see [anthropics/claude-code#102264](https://github.com/anthropics/claude-code/issues/102264)). This brings the card back as a small local web page, kept up to date in the background, with a `/my-usage` command in Claude Code to open it. It can show your local Codex and Google Antigravity usage the same way.

**[Try the live demo](https://rzhang569.github.io/claude-usage-page/)** (made-up data). Works on macOS and Windows.

Unofficial; not affiliated with Anthropic, OpenAI or Google.

![Overview tab, demo data](docs/overview.png)
![Models tab, demo data](docs/models.png)
![Profile style, demo data](docs/profile.png)
![Antigravity, demo data](docs/antigravity.png)

*Screenshots use made-up data.*

## What it shows

- **Overview**: sessions, messages, total tokens, active days, peak hour, favorite model, longest and current streak, longest task, most active day, a 26-week heatmap and the input / output / cache split.
- **Models**: tokens per day stacked by model, and a table with each model's share and token types.
- **Classic and Profile**: the card above, or a profile page with five totals and a year of daily, weekly or cumulative tokens. Both follow your browser's language, or pick English or Chinese with the language button.
- All / 30d / 7d ranges. Hover anything for exact values. Streaks and the heatmap always cover your whole history.
- **Longest task** runs from a message you send to the end of the reply. A gap over 30 minutes ends it, so a sleeping computer doesn't count.
- Pick auto, light or dark appearance, where auto follows your computer, and an orange or a blue color theme for Classic (Antigravity's Classic has a look of its own). These settings, the view, the language and the API cost switch sit behind the **⚙︎** button.
- **API cost** (Classic): what the same usage would cost through the Claude, OpenAI or Gemini API at list prices, under the token split, per day on hover and per model on the Models tab. The **$ API cost** button turns it off. See [API cost estimate](#api-cost-estimate).

When the numbers update:

- **`/my-usage`** always rebuilds first, then opens the page, so you see the latest numbers right away.
- **Opening or reloading the page yourself** rebuilds it if the last build is over a minute old, which usually takes about a second. Within that minute you see the last build.
- **A page left open** reloads itself every 10 minutes, following the same one-minute rule.
- **With no page open**, a background job rebuilds every hour.

Only the new part of each transcript is read, so long sessions stay fast.

## Where the numbers come from

The page reads everything locally and sends nothing anywhere. (The optional sidebar card's extension hands the same data to whatever calls it, and the card shares your Claude Code usage between your computers through your Claude account unless you turn that off; see [Sidebar card](#sidebar-card-optional-claude-desktop-app).)

### Claude Code

- Tokens come from the transcripts in `~/.claude/projects/`, counting each API response once.
- History older than the transcripts comes from `~/.claude/stats-cache.json`, the file behind `claude /stats`. It keeps totals for days whose transcripts Claude Code has since cleaned up, so long-time users don't lose their early months. Where transcripts survive for a day and model, they count instead: that file counts some responses more than once (about twice as many tokens on most days we checked), while Claude Code's own cost tracking matches one count per response. The catch: if Claude Code deleted some of a day's transcripts before this page first read them, the ones left stand for that whole day and model, so that day can read low.
- Messages and sessions up to the day that file was last written come from it; later ones from the transcripts. A forked session counts on the day it went its own way, not on the day of the history it copied.
- A parse cache keeps what it has seen, so transcripts deleted later by Claude Code's cleanup still count.

Token totals for older days can therefore be lower than `claude /stats`. Two more differences: `stats-cache.json` splits days in UTC, so those older days change at UTC midnight while newer days use your local time; and days known only from its totals have no input / output / cache split, so theirs is estimated from each model's overall mix (marked with ≈).

"Your local time" is your computer's time zone when the page is built. If you travel across time zones, the boundaries between days move with you: an hour of usage near midnight can move to the neighboring day, so a day's total, the peak day or a recent window such as 7d can change, while the all-time totals stay the same. Back in your usual time zone, the days are as before.

### Codex

A switch at the top shows Codex in the same views. OpenAI's own Codex page adds up all your devices in the cloud; this one shows only what this computer holds, so the two can differ.

The page shows only the tools with history on this computer, so with just one of them there is no switch. A tool you add later appears at the next rebuild, and one whose folder (`~/.claude`, `~/.codex` / `CODEX_HOME`, or `~/.gemini/antigravity-cli`) you delete disappears; its history stays in the parse cache, left out of the page and the sidebar card's data, and returns if the folder does.

- Days, models and tasks come from `~/.codex/sessions/`, counting each API response once. Only token counts and timestamps are kept, never what was said.
- Days are split in UTC, like OpenAI's page, so the Codex view can show a different date from the Claude Code one in the evening. Automatic approval reviews are left out too.
- **Longest task** uses the run time Codex records for each task, the same figure as its profile page. It can be shorter than the time between start and finish, and it isn't measured the same way as Claude Code's.
- Each Codex response counts once, by its id, wherever it shows up: a forked thread's copy of its parent's history, or the replay in the file Codex writes when you edit an earlier message. A forked thread's copied messages count once by id, and its copied usage counts for the parent. When the parent's own file is gone, the fork's copy of its records prices it. Threads an earlier version of this page cached keep their totals, days and messages; a fork's copy adds only what came after them. Archived threads (`archived_sessions`) count like the rest.
- Known limits, each needing an unusual mix of Codex history: a fork whose file Codex had already compressed when this page first looked is known only from Codex's database, whose total for it includes what it inherited, so that part counts twice; an edited thread whose replayed rows carry no ids (older Codex formats) can count those rows twice; while an edited thread's original file is still readable, usage in its replacement after Codex compressed that is missed; and a parent cached by an earlier version only as a header, or a file that grew on an earlier version after this one cached it and is gone now, can lose some messages or a copy's prices.
- Threads whose session files Codex has compressed, or that have no token rows, come from Codex's state database, as does what a thread used after the last build before its file was compressed. They only have a total, so it is shared over the active days in the thread's life and its input / output / cache split is estimated (marked with ≈). While a thread's file is readable, the file is what counts.

### Antigravity

Google's Antigravity CLI (`agy`) shows how much quota is left, but keeps no usage statistics. With its history on this computer, the switch at the top shows it in the same views.

- The page calls it Antigravity, but only the command-line tool (`agy`) is counted: not the desktop app or IDE, and not Gemini on the web or in AI Studio.
- Counts come from each conversation's log, `~/.gemini/antigravity-cli/brain/<id>/.system_generated/logs/transcript.jsonl`. Only token counts, model names and timestamps are kept, never what was said, and nothing else in `~/.gemini` is opened. `transcript_full.jsonl` beside it repeats the same counts, so it is left out. Conversations deleted later still count, from the parse cache.
- **Input** leaves out cached tokens, which have their own column. **Output** includes thinking, as Google bills it. Cache writes aren't in the logs: Overview leaves them out, and the Models table shows "—". A canceled reply counts what it had used.
- Reasoning effort is dropped from the model's name: `gemini-4-hydrogen-high` and `-low` are both Gemini 4 Hydrogen.
- **Messages** are the ones you sent plus the replies with text; steps that only call tools aren't. A subagent's tokens and its replies with text count, but it isn't a session. Days follow your local time.
- **Longest task** runs from a message you send to the start of the last step, because the logs record when a step starts, not when it ends. The time the last reply took is missing, so it reads a little short. A gap over 30 minutes ends a task here too.
- A forked conversation should count only what came after the fork: rows it shares with its parent count once, and the fork is a session of the day it went on. This was tested with made-up logs, not a real fork.
- Not counted either: other computers, and model calls the log doesn't show, such as ones that failed.

### API cost estimate

This is what the recorded usage would cost if you paid for it through the API at list prices. It is not your bill: a Claude, ChatGPT or Google AI subscription is billed separately.

- Prices live in [`pricing.json`](pricing.json), copied from [Anthropic's](https://platform.claude.com/docs/en/about-claude/pricing), [OpenAI's](https://developers.openai.com/api/docs/pricing) and [Google's](https://ai.google.dev/gemini-api/docs/pricing) pricing pages, with the date they were last checked (shown on hover). Edit it and reinstall when a price or model changes.
- Each API response is priced once, before anything is added up. For Claude that includes 5-minute and 1-hour cache writes, fast mode, US-only inference, Haiku 5.5's long-prompt rate and web searches. For Codex it includes the Fast (formerly Priority) and Ultrafast tiers, the long-context rate over 272K input tokens per request, and $0.01 per hosted web search (page opens and finds in a page are free). Codex cache writes are priced at the 30-minute rate. Ultrafast's promotional rate ends on OpenAI's date in Pacific time. A session started in an older Codex and resumed in a newer one counts only its newer part, in tokens as in cost.
- Antigravity CLI calls use the Gemini API's Standard paid rates, each day at the price valid that day. The Gemini models listed have no separate long-context rate. Claude and GPT models used through Antigravity are counted but not priced. From January 12, 2027 Google charges 1.25× the input rate for cache writes on Gemini 4 models; the logs don't count those, so from then on the estimate can be low (the page says so on hover). Google Search fees aren't in the logs either.
- Not priced, and shown as a share of the tokens the estimate covers (each response once, except `stats-cache.json` totals, taken as they are): models or tiers with no listed price, or a token type with none (only that type); history kept only as totals, such as `stats-cache.json` days with no transcript and Codex threads known only from its state database; transcripts cached before this feature whose files are gone, because their cache durations or tier weren't recorded; and Codex sessions from versions that didn't save the service tier, where Fast can't be told from standard.
- History before `stats-cache.json` was last written is counted and priced from the transcripts still on this computer; what only that file's totals know stays unpriced. If Claude Code cleaned some transcripts up before you installed this page, that part can be low, and the page says history is partly estimated.
- Batch discounts, regional endpoints other than Claude's US-only option, and tool fees other than web search are not included.

## Install

Needs Python 3, and at least one of Claude Code, Codex and the Antigravity CLI.

### macOS

```bash
git clone https://github.com/rzhang569/claude-usage-page.git
cd claude-usage-page
./install.sh
```

Then open <http://127.0.0.1:8788/>, or type `/my-usage` in Claude Code. Use another port with `PORT=8790 ./install.sh`.

The installer copies the scripts to `~/.claude-usage-page/`, adds two launchd jobs (rebuild every hour; serve the page on 127.0.0.1 only, which serves the page and nothing else) and writes the skill to `~/.claude/skills/my-usage/`. Run it again after pulling to update.

Uninstall with `./uninstall.sh`: it removes the launchd jobs, `~/.claude-usage-page/` and both skills. This also deletes the parse cache (`cache-v4.json`), which holds history for transcripts Claude Code has since cleaned up and can't be rebuilt. To keep it, copy the file out before uninstalling, copy it back after reinstalling, then run `python3 build.py` in that folder. (`cache.json`, if present, is the cache of an earlier release, kept so going back to one still works.)

### Windows

Install Python 3 from [python.org](https://www.python.org/downloads/) first (the Microsoft Store stub won't do). Then, in PowerShell:

```powershell
git clone https://github.com/rzhang569/claude-usage-page.git
cd claude-usage-page
powershell -ExecutionPolicy Bypass -File install.ps1
```

Then open <http://127.0.0.1:8788/>, or type `/my-usage` in Claude Code. Use another port with `-Port 8790`. No admin rights needed.

The installer copies the scripts to `%USERPROFILE%\.claude-usage-page\`, adds two Task Scheduler tasks (`claude-usage-page-build` every hour, `claude-usage-page-serve` at sign-in; both run without a console window) and writes the skill to `%USERPROFILE%\.claude\skills\my-usage\`. Run it again after pulling to update.

Uninstall with `powershell -ExecutionPolicy Bypass -File uninstall.ps1`: it removes both tasks, `%USERPROFILE%\.claude-usage-page\` and both skills. This also deletes the parse cache (`cache-v4.json`), which holds history for transcripts Claude Code has since cleaned up and can't be rebuilt. To keep it, copy the file out before uninstalling, copy it back after reinstalling, then run `python build.py` in that folder. (`cache.json`, if present, is the cache of an earlier release, kept so going back to one still works.)

Claude Code's, Codex's and Antigravity's own files are never touched on either system; only the two skills are added. There is no command for Antigravity: open the page and pick it at the top.

The installer also adds `$my-usage` to Codex, which replies with a link that opens the Codex view beside the chat. Both commands are added even if one of the tools isn't installed yet, so they're there when it is.

`/my-usage` shows up only in sessions started after the install: Claude Code reads its skill list when a session starts, so sessions that were already open won't list it. Start a new session, or restart Claude to make it appear in existing ones.

### Other systems

`build.py` and `serve.py` are plain Python with no dependencies. Run `python3 build.py` on a timer (cron, a systemd timer) and `python3 serve.py` at login, or just open the generated `index.html` in a browser. Set `CLAUDE_CONFIG_DIR` if your Claude Code data isn't in `~/.claude`.

## Sidebar card (optional, Claude desktop app)

The same card can live in the Claude desktop app's sidebar, so it's one click away without a browser tab. It needs the page installed as above. Two parts:

- **An extension** (`claude-usage-page.mcpb`), a tiny local server with two tools. `get_usage` (read-only) hands the card the `data.json` the page's build writes next to `index.html`, and the `template.html` installed with the page, after asking the page server to rebuild if the data is over a minute old. Whatever calls it gets the whole snapshot (your computer's user name, activity, models, tokens and estimated costs): the card, or Claude, if you let it use the tool in a conversation. `save_devices` writes your other computers' usage, as the card synced it, to `devices.json` in the same folder, so the browser page shows them too. The extension reads and writes nothing else and connects only to `127.0.0.1`.
- **The card** (`sidebar.html`), published as a private artifact and pinned. It draws the installed `template.html` with that data, so it looks and behaves like the browser page, follows it when you update the page, and refreshes every 10 minutes while open.

To set it up:

1. Run `python3 sidebar/make.py` (on Windows, `py -3 sidebar\make.py`, or `python sidebar\make.py` if you don't have the `py` launcher). It writes both files to `dist/`.
2. Open `dist/claude-usage-page.mcpb` with the Claude app and click **Install**. `make.py` prints the command for your system:
   - macOS: `open -a Claude dist/claude-usage-page.mcpb`
   - Windows: the app doesn't register `.mcpb` files, so double-clicking one doesn't reach Claude. With Claude running, in PowerShell from the repository folder:

     ```powershell
     & "$env:LOCALAPPDATA\Microsoft\WindowsApps\claude-desktop.exe" "$PWD\dist\claude-usage-page.mcpb"
     ```

     This was checked with the app installed from the Microsoft package (the one under `WindowsApps`) and already running; starting Claude this way, or other kinds of install, haven't been tried.
3. In the Claude app's Code tab, ask Claude to publish `dist/sidebar.html` unchanged as an artifact with these capabilities, and to pin it:

   ```json
   {"mcp": {"servers": [{"server": "host:Claude_Usage_Page", "tools": ["get_usage", "save_devices"]}]}, "db": {}, "user": {}}
   ```

4. Open the card from the sidebar. The first time, allow it to use the extension. When it first saves your other computers' usage, Claude asks once more; tick **Don't ask again** to keep it from asking every time.

To update: install the page again as above, and the card follows it at its next refresh (reopen it to see the change sooner). The extension itself changes rarely; when `sidebar/manifest.json` shows a higher version than the one installed, rebuild with `sidebar/make.py`, open the new `claude-usage-page.mcpb` as in step 2 and click **Update**. (The app offers Update only for a higher version; with the same version it offers only Uninstall.) A card published before version 0.2.0 of the extension carries its own copy of the page: publish `dist/sidebar.html` to the same artifact once more, and it follows the page from then on. A card published before 0.3.0 shows only the computer it's open on: publish `dist/sidebar.html` to the same artifact with the capabilities above to add device sync.

The card only works inside the Claude desktop app with the extension turned on; anywhere else it says so and points to the browser page. Pins follow your Claude account, so the card also appears on your other computers: install the page and the extension there, but don't publish another card. If the pin doesn't show up in that computer's sidebar yet, open the card's link inside the Claude app. Until the page and the extension are installed, the card says what's missing. Going back to a release from before the card leaves its data behind, so the card asks for the current version instead of showing numbers that no longer change. To remove it, unpin and delete the artifact, and remove the extension in the app's settings.

### Several computers

With the card on more than one computer, each one adds its Claude Code usage to your Claude account, and every card shows all of them: a dropdown at the top picks **All computers**, **This computer** or one of the others, in both views and on the browser page. Totals add up, a day used on two computers counts once, and the longest task is the longest on any of them. Codex stays per computer, since its own usage page already covers your account, and so does Antigravity.

- **What's shared:** per day, the counts the page draws (messages, sessions, tokens and estimated cost per model, activity per hour, the longest task), plus the computer's name and system. Not your computer's user name, never a conversation.
- **Where:** in your own private part of the card's data in your Claude account. Nobody you share the card with can read it.
- **When:** whenever a card opens or refreshes on a computer, it saves that computer's usage and reads the others'. A computer you haven't opened the card on lately shows its usage as of then; the footer says when.
- **The browser page** shows the other computers too, as this computer's card last saved them (to `devices.json`, through the extension). Claude lets the card save only right after you do something in it. The first time, a line with an **Allow** button asks; once a save has gone through, the copy catches up whenever you click anywhere in the card, and the browser page shows it when reloaded a minute or more after its last build. The **Allow** line comes back while the browser page is missing a computer, or when Claude turned a click's save away.
- **The name** is the computer's network name; change `name` in `device.json` next to the page to rename it. A computer set up again, or a new computer that took the old one's Claude Code history along, gets a new id. The old copy is removed once it has gone three days without updating, but only if its history is exactly the new computer's own, so it isn't counted twice. A `device.json` copied to a new computer with the home folder is noticed, and the new computer gets its own id.
- **To stop:** publish the card again with only `mcp` in step 3 (no `db` or `user`). It then shows the computer it's open on and shares nothing. What was already shared stays in the card's data in your account until you delete the card.

## Tests

Run the standard-library-only test suite from the repository root:

```bash
python3 -m unittest -v
```

Tests generate fake Claude, Codex and Antigravity data and application copies in temporary directories, set `CLAUDE_CONFIG_DIR`, `CODEX_HOME` and `ANTIGRAVITY_CLI_HOME` there, and start server subprocesses on free localhost ports. They do not use or modify your real data or installed usage page. The tests of the page's own script, the sidebar extension and the card's loader need Node and are skipped without it.

## License

MIT
