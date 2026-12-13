# Security policy

## Reporting a vulnerability

Please don't open a public issue for security problems. Report them privately through GitHub:
**Security > Report a vulnerability** on this repository
([direct link](https://github.com/seggewiss/blunderprint/security/advisories/new)).

You'll get an answer within a week. Please include what you found, how to reproduce it, and which version
you used.

## Supported versions

Only the latest release gets security fixes.

## What Blunderprint handles

- **Secrets**: an Anthropic API key and a Lichess OAuth token. They're encrypted with Windows DPAPI, or kept in
  the system keyring on macOS and Linux, never stored in plain text.
- **Network**: HTTPS to lichess.org, tablebase.lichess.ovh, api.chess.com and api.anthropic.com. During
  **Connect Lichess** a local web server listens on 127.0.0.1 (a random port) for the OAuth redirect, checks
  the `state` parameter, and stops after one answer.
- **Local programs**: Stockfish, and Claude Code if you choose it for the coach. Claude Code runs with no tools
  and none of your own Claude Code setup.
