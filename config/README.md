# Runner config

`runner.json` decides which model a run uses. Secrets (the Bitdeer key) stay in `SIMS/.env`; each app's ports and
token stay in `envs/<app>/.env`.

## Switch between local and remote

Set `"model"` to one of the names under `"models"`:

```json
"model": "local"      // Qwen on this machine, free
"model": "glm-5.3"    // GLM-5.3 on Bitdeer, paid per token
"model": "glm-5.3-16k" // the same model at a 16K student window: summarises sooner, costs less (todo/002)
```

For one run only, without editing the file: `MODEL=glm-5.3 node experiments/02-todo-mcp.ts`.
Each `attempt.json` records which entry ran (`modelChoice`) and whether `MODEL` chose it.

## Fields

| Field | For | Meaning |
|---|---|---|
| `model` | top level | the entry runs use |
| `budget` | top level | per attempt, for remote models: `requests` and `tokens` (prompt + output); past either, the run stops |
| `type` | every entry | `"local"` or `"remote"` |
| `id` | every entry | local: the harness catalogue name; remote: the provider's model id |
| `student` | remote | the local model the run is shaped for: its prompts, tool format and sampler |
| `ctxSize` | remote | the student's window, at least 4096. It decides when the conversation is summarised (below) |
| `thinkingRoom` | remote, optional | tokens added to an output cap for a model whose thinking cannot be turned off (default 0) |
| `noThinking` | remote, optional | request fields that turn thinking off, sent when the harness asks for no thinking |
| `budget` | remote, optional | this model's own budget instead of the top-level one |

GLM-5.3 on Bitdeer has no working `noThinking` (notes04 §6), hence its `thinkingRoom`.

The budget (150 requests, 4M tokens) is sized for todo/002, the longest task: about 70–90 requests, most of them
repeating the conversation so far (Bitdeer serves the repeated part from its cache).

## When a remote run summarises

When the conversation reaches this share of `ctxSize` (fixed by the harness, the same as on the device):

| `ctxSize` | Summarises at |
|---|---|
| 4096 | 3,072 tokens (75%) |
| 8192 | 6,144 (75%) |
| 16384 | 13,926 (85%) |
| 32768 | 29,491 (90%) |
| 65536 | 62,259 (95%) |

Smaller `ctxSize`, earlier summaries. Local runs take their window from the model the harness loads.

## Add a model

Add an entry under `"models"` and set `"model"` to its name. A typo or a missing field stops the run before it
starts, naming the field.
