# Evaluator guide

[Run AXIOM first](../QUICKSTART.md) · [Five-minute demonstration](DEMONSTRATION_SCRIPT.md) · [Traceability](CHALLENGE_REQUIREMENTS_MAPPING.md)

1. From the authorized checkout, follow the startup commands. On an already prepared Windows checkout, run `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1`.
2. Open the [dashboard](http://127.0.0.1:3000/dashboard) and [readiness endpoint](http://127.0.0.1:8000/ready). The default rules-only mode requires no API key. For optional model testing, use **Settings → AI Providers** and [the gateway guide](AI_GATEWAY.md).
3. Create a tender and upload approved PDF, XLSX, PNG/JPEG, TXT or ZIP files. Use the [synthetic sample material](../synthetic-fixtures/README.md) or generate an isolated demonstration via the [demo runner](DEMO.md). Choose **Balanced** and start analysis.
4. In the workspace, inspect **Pumps** for requested supply and individual requirements. Open an evidence link to see the source. Use **Compliance**, **Revisions**, and **Zero-Loss** to inspect commercial wording, amendment scope and unresolved items.
5. Ask Copilot “How many pumps are required?” and review tool evidence and citations. Then use **Export** to download PDF, Excel or JSON.
6. Follow [Testing](TESTING.md) and [Benchmarks](BENCHMARKS.md) to reproduce observed checks. Read [Known limitations](KNOWN_LIMITATIONS.md) before treating outputs as procurement-ready.

Repository access is private. Request collaborator access through the owner and use the authorized repository URL. [Email Krishna Somnath Baviskar](mailto:krishnabaviskar40@gmail.com) · [GitHub](https://github.com/krishna-baviskar)
