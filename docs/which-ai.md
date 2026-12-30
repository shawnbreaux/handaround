# Which local AI finds the most mistakes in code

A test of eleven AIs in Ollama, December 29, 2026. All got the same made-up code with mistakes planted in it.

**In short**

- **Let it think.** With thinking on, the better AIs found clearly more mistakes and made fewer false claims. `handaround local` does this with `--think`.
- **Of the AIs up to 37 GB:** Qwen3.8 27b and Qwen4 35b came out best, too close together to call a winner. gpt-oss 20b is close behind.
- **On a large graphics card:** gpt-oss 120b found the most. Without thinking its lead over the smaller ones is clear. With thinking, its lead over Qwen3.8 27b is too small to prove anything.

## With thinking

| AI | Size | Mistakes found | 95% range | Claims that match no planted mistake, per piece | Right function wrongly blamed |
|---|---|---|---|---|---|
| gpt-oss 120b | 65 GB | **91.8%** | 88.9 to 94.0 | 0.30 | 8% |
| Qwen3.8 27b | 18 GB | **90.0%** | 86.8 to 92.4 | 0.14 | 5% |
| Qwen4 35b | 37 GB | **86.8%** | 83.3 to 89.6 | 0.19 | 5% |
| gpt-oss 20b | 14 GB | 85.4% | 81.8 to 88.4 | 0.49 | 5% |
| DeepSeek-R1 32b | 20 GB | 63.6% | 59.0 to 67.9 | 0.46 | 13% |
| DeepSeek-R1 14b | 9 GB | 53.1% | 48.4 to 57.7 | 0.73 | 21% |
| GLM-4.7 Flash | 19 GB | 41.9% | 37.4 to 46.6 | 0.37 | 6% |

GLM ran out of room in 30 of its 111 answers, so with more room it may do better.

Two large ones got only a part of the pieces before the time was up. On those same pieces the best ones did better too:

| AI | Size | Pieces | Found | gpt-oss 120b on the same | Qwen3.8 27b on the same |
|---|---|---|---|---|---|
| Ripple Preview 65b | 39 to 46 GB | 36 | 70.4% | 93.0% | 92.3% |
| DeepSeek-R1 70b | 43 GB | 40 | 58.9% | 93.0% | 91.8% |

## Without long thinking

| AI | Found, first round | Found, second round | Claims that match no planted mistake, per piece (first round) |
|---|---|---|---|
| gpt-oss 120b (thinks a little) | **85.4%** | not run | 0.52 |
| Qwen3-Coder-Next 80b (cannot think) | 79.7% | not run | 2.86 |
| Qwen4 35b | 78.8% | 73.1% | 0.49 |
| gpt-oss 20b (thinks a little) | 75.4% | 77.7% | 1.80 |
| Qwen3.8 27b | 72.4% | 65.4% | 0.50 |
| Devstral Small 2 24b (cannot think) | 67.9% | 68.8% | 1.75 |
| GLM-4.7 Flash | 40.3% | 30.5% | 2.23 |

DeepSeek-R1 and Ripple think even when they are asked not to. They ran out of room here, so only their results above count.

The same AI on the same code can differ by several points from one round to the next: Qwen4 35b found 78.8%, 73.1% and, on another machine, 74.7%.

## Which differences are real

Each pair was compared on the same mistakes (McNemar's test). The number says how often luck alone would give a difference this large.

| Comparison | Found only by the first : only by the second | Luck alone |
|---|---|---|
| Qwen4 35b, thinking : not thinking | 55 : 20 | 1 in 10,000 |
| Qwen3.8 27b, thinking : not thinking | 86 : 9 | less than 1 in 10,000 |
| gpt-oss 120b : Qwen4 35b, both without long thinking | 59 : 30 | 3 in 1,000 |
| gpt-oss 120b : Qwen3.8 27b, both thinking | 20 : 12 | 22 in 100, so **not proven** |
| gpt-oss 120b : Qwen4 35b, both thinking | 33 : 11 | 1 in 1,000 |
| Qwen3.8 27b : Qwen4 35b, both thinking | 29 : 15 | 5 in 100, on the edge |
| Qwen4 35b : gpt-oss 20b, both thinking | 40 : 34 | 56 in 100, so **not proven** |

With this many comparisons a result on the edge can easily be luck. On the second machine, on 77 of the pieces, Qwen3.8 27b against Qwen4 35b was 16 : 12, which shows no difference.

Two AIs together found more than either alone. Qwen4 35b and gpt-oss 20b, both thinking, found 94.5% between them. Their false claims add up too.

## How it was done

- 111 pieces of made-up code, 31 to 87 lines each: Python, JavaScript and bash. In each, four functions had one mistake and one was right.
- 439 mistakes. For each one a check passes on the right version and fails on the version with the mistake.
- A mistake counts as found when the AI names its line or the line next to it, in the same function. Counting every hit in the same function gives higher numbers and nearly the same order.
- Ollama 0.40.25 with each AI's standard size for download, on a rented RTX 6000 Ada (48 GB) and a rented A100 (80 GB). 3,039 answers in all.
- The AI knew that there could be mistakes, but not how many.

## What it does not show

- **Mistakes in real projects.** These were small, planted, and on one line each. Real ones are harder, and the numbers there will be lower.
- **Speed on your computer.** Four or eight questions ran at once on rented cards.
- **Every false claim is not false.** Some of the claims in the "match no planted mistake" column are fair remarks, and some name the right mistake at the wrong line. Read by hand, both kinds turned up among those of the two best AIs.
- **Other work.** Summaries, writing and questions about texts were not tested here.
