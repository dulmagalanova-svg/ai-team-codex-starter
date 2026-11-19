# Implementation Plan

## MVP 0.1 — first text agent

1. Define a fail-closed local configuration and owner-only Telegram boundary.
2. Implement Telegram text polling and a read-only ephemeral Codex adapter.
3. Persist only offset and short local dialogue history.
4. Add protected local configuration, role template and read-only doctor.
5. Verify unit tests, Python/shell syntax and scan the tree for secret patterns.
6. Commit locally; publish only after the owner selects repository visibility.

## Pilot verification

1. Test on clean macOS with a supported ChatGPT/Codex account.
2. Test on clean Windows through WSL2.
3. Test on Ubuntu and document an optional persistent service separately.
4. Replace `REPOSITORY_URL` in README after private pilot publication.

## Later extensions

- voice, photos and documents;
- OpenRouter model adapter;
- Google tools and external knowledge;
- multiple isolated agents and shared task handoff;
- server service, backup, update and rollback.

None of these extensions is presented as already working in MVP 0.1.
