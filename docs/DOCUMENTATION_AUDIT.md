# Documentation and confidentiality audit

[Documentation](README.md) · [Evaluator guide](EVALUATOR_GUIDE.md) · [Testing](TESTING.md)

## Submission blocker

Three tracked files in `output/` exactly match the private generated artifacts by SHA-256: `executive.pdf`, `comprehensive.pdf`, and `comprehensive.xlsx`. The tracked PDFs also contain private tender identifiers. The original local checkout includes those paths in its Git history. They must be excluded from any public update and reviewed before sharing that original history. The tracked `output/axiom_video_demo.mp4` was not cleared for confidential content.

The documentation pass did not delete tracked artifacts, change Git history, publish anything, or grant access. The root `output/` ignore rule prevents new local copies from appearing as normal untracked files. Existing tracked files and previous commits remain visible to anyone who has repository access.

## Scope

- Checked tracked paths and history for private output and runtime locations. Private benchmark fixtures and runtime storage were verified as ignored. The original challenge archive and source documents were not present among tracked PDF, ZIP or workbook paths reviewed.
- Ran a targeted token and private-key pattern check on tracked text. Matches appeared in three test modules. This is a limited pattern scan rather than a credential or full-history audit.
- Generated the API inventory from the current source and compared startup instructions against the launcher and manifests. The already-running API was healthy and used an older PDF schema. Fresh isolated browser services verified the documentation workflow.
- Checked the GitHub author destination. LinkedIn was referenced by the verified profile, but direct network verification was unavailable. The requested email is a mailto link.
- Container startup and a clean native dependency install were not rerun. Mermaid syntax, Markdown links and asset checks are recorded below.
- New screenshots came from an isolated synthetic run. The tracked submission video was outside that capture.

## Verification results

- Parsed all 17 Mermaid diagrams in local Chromium using Mermaid 11.
- Checked 383 relative file, heading and image links with zero unresolved.
- Decoded and visually reviewed 17 synthetic screenshots, and parsed both repository branding SVGs as XML.
- The reviewed public update is prepared from the clean target branch. It excludes the private exports, demo video and confidential history.
