# Claude usage: what is measured, from where, and what isn't available

Three different things get called "usage". Sabrina keeps them apart and never guesses.

| Metric | Source | Shown where | Accuracy |
|---|---|---|---|
| **Sabrina's API spend** (today, this month, by model, cache reads, calls) | Every API call Sabrina makes records the `usage` the API returns (input, output, cache read/write tokens, web searches) in `~/.config/sabrina/api_usage.jsonl` | Dashboard > Usage; device Usage page (tap the ring) | Token counts are exact. **Dollars are estimates** from Anthropic's list prices (Haiku 5.5 $0.10/$0.50, Sonnet 5.5 $2/$10, Opus 5.5 $4/$20 per million tokens; web search $10 per 1,000). Anthropic's billing is the truth. |
| **Monthly limit** | `~/.config/sabrina/api.json` (default $50; `./sabrina api-limit 200` or the dashboard) | Same | Enforced before every call: when the estimate reaches the limit, Sabrina stops using the API and says so. |
| **Managed Claude Code sessions** (model, tokens, context %, cost estimate, state, duration) | Claude Agent SDK: `ResultMessage.usage` / `model_usage` and `ClaudeSDKClient.get_context_usage()` | Dashboard command centre; device Claude Code and Usage pages | From the SDK. The cost figure is the SDK's estimate; if Claude Code runs on your subscription it isn't a bill. |
| **Your own Claude Code sessions** (VS Code / Terminal) | Read-only tail of `~/.claude/projects/<project>/<session>.jsonl`: last activity, model, context tokens of the latest turn | Dashboard "Your own Claude Code sessions" | Context = input + cache-read + cache-write tokens of the last turn. The percentage assumes the model's maximum window (1M), which may differ from your configured window. |
| **Claude plan usage / limit windows** | None available | Shown as **Unavailable** | No official interface exposes subscription usage to local tools. |
| **Account-wide API spend and remaining credits** | Needs the Usage & Cost Admin API with an **Admin API key** (`sk-ant-admin...`) | Shown as **Unavailable** | A normal key can't read balances. Sabrina doesn't accept an admin key as her normal key. Adding a separate, read-only admin-key integration would be a deliberate extra step (not built). |

## Model routing (and why)

| Route | Model | Effort |
|---|---|---|
| Direct Mac commands | none (pattern match) | |
| Chat, quick questions, unusual command phrasings (with Mac tools) | `claude-haiku-5-5` | low, thinking off |
| Shopping / current info / "think it through" | `claude-sonnet-5-5` + web search and web fetch | **max** (Caleb's request; changeable on the dashboard) |
| Coding / firmware changes | Claude Code sessions (Agent SDK, your Claude Code login) | Claude Code default |

The key check (`./sabrina api-check`, free `GET /v1/models` plus one tiny Haiku call) confirmed this key can use all three models. Measured: about 418 ms and $0.000003 for the test call.
