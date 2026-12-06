# Contributing

[Start AXIOM](QUICKSTART.md) · [Engineering governance](AGENTS.md) · [Testing](docs/TESTING.md)

Work within the authorized private repository. Read governance, architecture and implementation status before changing features. Use synthetic test material. Keep original tender facts, interpretations, calculations and unresolved information distinct. Use domain modules directly where their behavior fits.

```powershell
& apps/api/.venv/Scripts/python.exe scripts/axiom.py lint
& apps/api/.venv/Scripts/python.exe scripts/axiom.py test
```

Update the implementation ledger with observed results and limitations. If API schemas changed, regenerate contracts with `scripts/axiom.py sync-contracts` and review the diff. Review staged file names and content before sharing. Keep runtime files and confidential fixtures out of Git.
