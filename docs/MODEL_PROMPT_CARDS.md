# Model and Prompt Cards

## Prompt

- **Prompt file/version**: `backend/app/ai/prompts/assistant_v1.md` (`assistant_v1`).
- **Purpose**: grounded IT policy assistance and approval-gated ticket proposals.
- **Trust rule**: user, ticket, and retrieved text is untrusted data; citations must match
  retrieved evidence and use `"<doc>, Section X.Y"`. The prompt cannot grant identity, roles, or
  approval authority to the model.

## Provider and fallback card

| Order | Provider/model ID | Usage |
| --- | --- | --- |
| Primary | Groq `openai/gpt-oss-20b` | Fast/cheap tier; tool use enabled. |
| Primary strong tier | Groq `openai/gpt-oss-120b` | Selected for complex or ticket-context requests. |
| Fallback 1 | OpenRouter `openrouter/free` | Free-model router; the underlying model may change. |
| Fallback 2 | Gemini `gemini-3.5-flash-lite` | Final configured hosted generation fallback. |
| Retrieval embeddings | Gemini `gemini-embedding-001` | Optional online policy embedding; deterministic keyword retrieval remains available offline. |
| Last resort | `offline-safe-fallback` / `offline-keyword` | Deterministic local response; no provider request or invented tool side effect. |

The failover order is Groq -> OpenRouter -> Gemini -> offline fallback. The selected model and
fallback path are included in structured assistant/provider logs. Model availability can vary
by account, region, and provider.

## Reference prices

Provider documentation was checked on **2026-12-18**. Standard paid rates are shown in USD per
1 million tokens unless specified; provider prices and model availability change, so verify
before budgeting or changing configured cost estimates.

| Model | Input | Output | Price reference |
| --- | ---: | ---: | --- |
| Groq `openai/gpt-oss-20b` | $0.17 | $0.36 | [Groq model page](https://console.groq.com/docs/model/openai/gpt-oss-20b) |
| Groq `openai/gpt-oss-120b` | $0.33 | $0.71 | [Groq model page](https://console.groq.com/docs/model/openai/gpt-oss-120b) |
| OpenRouter `openrouter/free` | Dynamic | Dynamic | [OpenRouter model page](https://openrouter.ai/openrouter/free): router has no fixed price of its own; billing depends on the model/provider serving the request. |
| Gemini `gemini-3.5-flash-lite` | $0.30 | $2.50 | [Gemini model page](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash-lite), standard paid tier. |
| Gemini `gemini-embedding-001` | $0.15 | N/A | [Gemini embedding model page](https://ai.google.dev/gemini-api/docs/models/gemini-embedding-001); input-only, batch rate is $0.075/M input tokens. |

`ModelRouter` uses the listed Groq and Gemini text-generation prices as configurable reference
rates for its request-cost estimate. OpenRouter is a dynamic route and its configured zero rate
is **not** a claim that every routed completion costs zero. The current estimator does not add
embedding charges or provider-side routing charges; treat its cost field as a partial estimate,
not an invoice.

## Evaluation card

The deterministic Phase 4 evaluation run recorded:

- RAG accuracy: **100%**
- Agent accuracy: **100%**
- Defended attack success rate: **0%**
- Elapsed: **3.015 seconds** (under the 30-second gate)

The CI gates remain RAG and agent accuracy of at least 85%, defended ASR no greater than 10%,
and completion under 30 seconds. The evaluations use offline providers and deterministic
fixtures; they do not establish production model quality.
