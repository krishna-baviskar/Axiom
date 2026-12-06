# Configure an AI provider

[Run AXIOM first](../QUICKSTART.md) · [Gateway architecture](AI_GATEWAY.md) · [Privacy](PRIVACY.md)

Start with a synthetic tender and the default `rules_only` configuration. This provides a baseline for upload, analysis, and export. Configure an optional provider when the task warrants semantic assistance.

## Local Ollama

1. Run Ollama with a locally installed model. In **Settings → AI Providers**, open **Ollama Local** and set the API base URL to the local daemon, typically `http://localhost:11434`.
2. Test the connection and discover available models. Select a model whose reported capabilities fit the task. A local daemon can serve cloud proxy models, so confirm that AXIOM recognizes the selected model as truly local.
3. In **Model Routing**, assign the local provider and model to the intended tasks. Keep cloud processing disabled. Run the synthetic tender and inspect gateway usage and execution traces to see which work used the provider. Deterministic stages may complete without model calls.

## Cloud and compatible endpoints

| Provider | Configure | Check after connection |
| --- | --- | --- |
| OpenRouter | Create a provider API key and enter it in the OpenRouter settings | Discover models and inspect capability and pricing metadata before assignment |
| Ollama Cloud | Create an Ollama Cloud key and configure the cloud provider card | Ensure the cloud adapter is selected independently of the local daemon |
| OpenCode Zen | Create a Zen key and use the Zen provider card | Choose a listed model and verify the protocol used by its adapter |
| Google Gemini | Create a Gemini API key and configure the Gemini card | Test availability and select a model supporting the intended task |
| OpenAI-compatible | Use a credential and base URL for the approved server | Confirm the host is allowed and that the server supports the routes and structured response format needed |

Enable cloud processing in the workspace budget or privacy settings, acknowledge the specific provider consent, and authorize external processing when starting the job. Configure paid-model settings and cost limits only where authorized. Enter credentials in backend-managed provider settings and keep keys out of screenshots, request examples, logs and source control.

## Diagnose a stalled run

| Observation | What to verify |
| --- | --- |
| Connection test passes, but there are zero provider calls | Confirm task routing, job authorization and whether deterministic processing already satisfied the task |
| Model appears in the catalog, but AXIOM excludes it | Check required capabilities, locality, pricing policy, and remaining budget |
| Authentication, rate limit, or timeout appears | Test the affected provider separately and inspect its reported health. A failed model call does not establish that extracted requirements are absent. |
| Structured response is rejected | Inspect the gateway trace for the task and chosen adapter. Compare the extracted result against source evidence before relying on a retry. |

The public documentation does not establish live provider availability, model pricing or account quotas.
