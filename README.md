# handaround

**Your main AI hands parts of a job to the other AIs you already have, and checks what comes back.** handaround is one Python file. Claude Code (or you, or any program that can run a command) uses it to ask two helpers at the same time:

- **Antigravity**, Google's online coding AI, for reviews, second opinions and research. It gets a cleaned copy of your project and can change nothing.
- **A local model** in [Ollama](https://ollama.com), such as Qwen, DeepSeek, Gemma or Llama, for private or simple text. That text never leaves your computer.

You need at least one of the two, not both.

[![A 48-second video without sound. One request is split between Antigravity and a local model, a password file and a Word file marked confidential are held back, both work side by side, and Claude checks their answers and drops a wrong one.](docs/handaround.gif)](docs/handaround.mp4)

<sub>A demonstration. The project and the AIs' answers are made up and the waiting is shortened; what is held back, the job headings and the "Answered by" lines come from a run of the real script. The [sharper MP4](docs/handaround.mp4) can be paused. Neither has sound.</sub>

## Why another one

There are bigger tools for this. handaround is for people who want these things more than a long list of features:

- **Private files stay behind, by default.** Keys, password files and files marked confidential are kept from the online AI, and it tells you what it held back. It also looks inside Word, Excel, PowerPoint, PDF and zip files. [What it can't see](#what-it-never-sends-to-antigravity) is written down too.
- **A follow-up never changes hands.** A text you gave to the local model cannot reach the online one through a later question.
- **It says when something went wrong.** A text that is too long is refused, not cut without a word. A helper that hangs is stopped. A helper that was refused a step but answered anyway gets a "check for gaps" note.
- **Nothing runs in the background.** No server, no window, no account of its own, and nothing that fills your main AI's memory while you are not using it.
- **One file, nothing to install with it.** It uses only what comes with Python.

## What you need

- **macOS or Linux** with Python 3.9 or later. Not Windows.
- **At least one helper:**
  - Google's [Antigravity command line](https://antigravity.google/docs/cli/headless/) (`agy`), signed in by you, or
  - Ollama with a chat model, for example `ollama pull qwen3:8b`.
- **For `--repo` and `--url`:** `git` and `curl`.
- **For PDF files on Linux:** `pdftotext`, from the package `poppler-utils`. A Mac reads them by itself. Without it, PDF files are held back.

## Set it up

Download this repository, then in its folder:

```bash
mkdir -p ~/.local/bin && cp handaround ~/.local/bin/
~/.local/bin/handaround setup
```

It makes a settings file and says which helpers it found. If you use Claude Code, one more command tells it what handaround is for. It adds a marked part to `~/.claude/CLAUDE.md`, after making a copy:

```bash
~/.local/bin/handaround setup --claude
```

Claude Code asks before it runs a new command. You can allow handaround there once you trust it.

**To remove it:** run `handaround setup --undo`, then delete the script and the folder `~/.handaround`.

## How to use it

With Claude Code, just ask in your own words:

> Review this project for bugs, and summarize my private notes file.

> Have the local model sort this list.

Or call it yourself:

| Command | What it does |
|---|---|
| `handaround antigravity --repo FOLDER "question"` | Antigravity reads a throwaway copy of a Git project |
| `handaround antigravity --dir FOLDER "question"` | The same for any folder. It stops if a private file is in it |
| `handaround antigravity --url PAGE "question"` | Fetches a web page or PDF for it to read. Can be repeated, up to 20 pages |
| `handaround antigravity --deep "question"` | A stronger, slower model |
| `handaround local --file FILE "what to do with it"` | The local model works on a text file |
| `handaround local --think "question"` | Lets it work a problem out first, if the model can |
| `handaround team --job antigravity "..." --job local "..."` | Up to 12 jobs in one go |
| `... --follow last "question"` | A follow-up with the same AI, also after a job that ran out of time |
| `handaround list`, `show`, `forget RUN` | The last runs, their answers again, and deleting one |
| `handaround share RUN "topic"`, `inbox` | Puts an answer into a folder you share, for example in Google Drive, and reads the notes there |
| `handaround check` | Which helpers are there? Asks them nothing |
| `handaround free` | Has the local model leave memory now |

`handaround --help` and the top of the [script](handaround) explain every option, exit code and setting.

## What it never sends to Antigravity

It checks this by itself, before anything goes out:

- **Files that look like secrets:** `.env` files, key files, password and token files, `.ssh`, `.aws` and the like, going by the name.
- **Files with a key inside,** of more than a dozen known kinds, and settings files with a password in them.
- **Files and folders you call private.** The word "confidential" is enough. Add your own words under `private_words`. It counts:
  - in the name of a folder: then nothing in that folder goes out,
  - in the name of a file, unless it is program code,
  - in the first lines of any text, a web page or a mail, or as a line of its own near the top of program code,
  - in Word, Excel, PowerPoint and OpenDocument files: at the top, in headers, footers, watermarks, sheet names, slides and labels,
  - in PDF files: at the top, and at the top or foot of any page.
- **Anything with a word from `never_online`,** a list that starts empty. A client's or a project's name fits there. It counts anywhere in a question, a name or a file.
- **Files it can't read:** scans without text, damaged and locked files, 7z and RAR archives, Pages, Numbers and Keynote files. Nobody can say what is in them, so they stay.
- **Questions with a password or key in them.**
- **Web pages inside your own network,** and pages whose name your computer cannot look up.
- **Any question or file given to the local model.**

With `--repo` such files are left out of the copy, and it says which ones. With `--dir` or `--file` it stops and sends nothing. The project's Git history is never copied.

**It goes by names, marks and shapes, not by understanding.** A private paper with an ordinary name and no mark is not recognized. Neither is a word that is only in a picture. Give those to the local model.

## Settings

`~/.handaround/settings.json`. Every line is optional. A mistake in the file stops handaround, so that a privacy rule is never lost without notice.

```json
{
  "local_models": ["qwen3:8b"],
  "private_words": ["confidential", "payroll"],
  "never_online": ["example client"],
  "google_account": "@example.com",
  "careful_names": ["new shop"],
  "careful_details": ["rent", "price"],
  "about_you": "I run a small bakery.",
  "shared_folder": "~/Documents/For the team",
  "seconds": 600
}
```

A name in `careful_names` may go into a question, but not together with an amount of money, an IP address or a word from `careful_details`: "what does a new shop need?" goes out, "is the rent of the new shop fair?" does not. Files and folders with such a name stay.

With no `local_models` it takes the largest chat model that leaves 6 GB of your memory free for everything else.

## What it does not do

- **It does not judge the answers.** Helpers make mistakes. Your main AI, or you, has to check them. `setup --claude` asks Claude Code to do that, but handaround cannot make it.
- **It does not make a hard question easier by asking more AIs.** Asking two AIs the same thing pays off only where a mistake would cost much. Splitting different work saves time.
- **It does not change your files.** The helpers only read and answer.
- **It has two kinds of helper, no more.** There is no Codex, Grok or API-key service in it.
- **It does not switch to another model at a usage limit.** It says so instead.
- **Models that run on Ollama's own servers are refused** as local models, because the text would leave your computer.
- **It keeps your questions and answers** in `~/.handaround`, readable by you only: the last 200 runs. `forget` deletes one.

## What was tested

| | How |
|---|---|
| The script itself | 91 tests with stand-ins for both AIs, on Linux with Python 3.9, 3.11, 3.12, 3.13 and 3.14 |
| The steps under "Set it up" | Followed in an empty home folder on Linux, with no helper, with only a local model and with only Antigravity (stand-ins) |
| On a Mac, December 30, 2026 | The same 91 tests with Python 3.9, `setup --claude` and `--undo` in an empty home folder, then a run with the real helpers on made-up text: Antigravity, and Qwen (`qwen4:35b-a3b`) in Ollama 0.40 |
| What that run showed | Word, RTF and PDF files with "Confidential" inside and a settings file with a password stayed on the Mac, and the same files without a mark went along. Antigravity found 4 of 4 mistakes in a small project. Qwen found 15 of 16 planted mistakes and 6 of 6 facts for a summary, got two follow-up questions right and found a line at the top of a text of 95,000 characters. One run, so take it as "it works", not as a score |
| Memory | It reads files in pieces: looking through a 250 MB text took about 40 MB of memory, Python included. A hundred files later nothing was left behind, in memory or open |
| A review by another AI | Antigravity read the whole script on December 30, 2026, with the question how something private could still get out. It named 25 points. The real ones are fixed, each with a test |
| Large AIs | On December 29, 2026, a code review and a follow-up with each of gpt-oss 120b, Qwen3-Coder-Next 80b, Ripple Preview 65b and DeepSeek-R1 70b, on a rented 80 GB card. All eight answers came back. Ripple took seven minutes for its review |
| Which AI finds the most mistakes | Eleven AIs, 439 planted mistakes: [the results](docs/which-ai.md). With `--think`, gpt-oss 120b found 92%, Qwen3.8 27b 90% and Qwen4 35b 87% |
| **Not tested yet** | Windows, very small computers |

Run the tests yourself with `python3 tests/run_all.py`. They use stand-ins, so they need no account, no model and no network. `python3 tests/real_trial.py` asks your real helpers, on made-up text only, and takes a few minutes.

## Google's terms

handaround runs Google's own `agy` program as it is, with your own sign-in, and never touches its sign-in data. In December 2026 Google's terms named running the command line without a window, and calling it from another tool, as supported uses. Terms change, so [read them](https://antigravity.google/terms) before you rely on that. Your questions to Antigravity count against your own usage limit.

handaround is not made or approved by Google, Anthropic or Ollama.

## Thanks

The idea for follow-ups with local models came from [omnitrix](https://github.com/MdHashim1011/omnitrix), a bigger app that connects many more AIs. The code here is written fresh.

## Licence

[MIT](LICENSE): use it, change it and share it, also in paid work. It comes without any guarantee.
