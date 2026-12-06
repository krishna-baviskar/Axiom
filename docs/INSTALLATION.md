# Installation

[Start AXIOM](../QUICKSTART.md) · [Configuration](CONFIGURATION.md) · [Deployment](DEPLOYMENT.md)

Use an authorized checkout. If invited to a private Git repository, clone its URL provided by the owner. Python is declared as 3.12 or later. The native verification used Windows with Python 3.14.2. A supported Node.js LTS is the recommended frontend baseline. The documentation workstation reported Node 26.5.0 and npm 11.17.0. See the [API dependency manifest](../apps/api/pyproject.toml), [frontend manifest](../apps/web/package.json), and [frontend lockfile](../apps/web/package-lock.json).

- The native installation uses an isolated venv and the `dev,intelligence` extras so OCR tests and ONNX inference are available. Clean package installation requires package registry access or an approved package mirror.
- Default rules-only processing requires no language model, cloud account, or GPU. Optional local models require separate Ollama setup and hardware sized to the selected model. No minimum RAM or GPU performance threshold has been measured for AXIOM.
- Use [Quickstart](../QUICKSTART.md) for Windows startup and migration commands. On Linux/macOS, the analogous venv executable is `apps/api/.venv/bin/python`, the API runs from `apps/api`, and the frontend uses `npm --prefix apps/web run dev`. Native Unix startup was not exercised in this documentation pass.
- The browser production build is `npm.cmd --prefix apps/web run build` on Windows. Use `npm.cmd --prefix apps/web run start` after compilation. For contract changes, run `scripts/axiom.py sync-contracts` with the backend interpreter.
