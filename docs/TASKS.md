# MVP 0.1 status

- [x] Audit the private bridge and exclude business-specific integrations.
- [x] Fail-closed config and owner allowlist.
- [x] Telegram text polling and replies.
- [x] Codex CLI adapter in read-only, no-approval, ephemeral mode.
- [x] Local dialogue history and Telegram update offset.
- [x] Interactive secret-safe configurator.
- [x] Agent-card template, doctor, README and MIT license.
- [x] Unit tests, syntax checks and repository secret-pattern scan.
- [ ] Real Codex smoke in an unrestricted student environment.
- [ ] Clean-machine macOS smoke test.
- [ ] Clean-machine Windows/WSL smoke test.
- [ ] Select private/public visibility and publish to a new GitHub repository.

The current managed workspace is read-only for the Codex runtime state, so the
real-model smoke could not initialize here. This is an environment limitation,
not a passed verification; the mock contract tests are green.
