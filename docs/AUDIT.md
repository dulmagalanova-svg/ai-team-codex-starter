# Audit of the Current Working Bridge

Audit source: `../telegram-attachments-fix/` and
`../docs/runbooks/codex-telegram-agent-architecture.md`.

## Reuse after sanitizing

- `codex_app.py`: JSON-RPC transport, thread start/resume, atomic thread state,
  turn lifecycle and dynamic tools. Remove Germiona defaults and hard-coded trusted
  MCP server names; make client name/version generic.
- `bridge.py / Config`: fail-closed token, numeric owner ID, Codex workspace and
  attachment directory validation. Remove legacy environment aliases from the
  teaching-facing contract, while keeping an explicit migration helper if needed.
- `TelegramTools`: reply, edit, react and safe document sending. Replace Germiona
  paths and separate Telegram transport from orchestration for testability.
- `AttachmentPipeline`: Telegram file metadata/download, unique local names,
  multiple photos and cleanup. Add explicit size/MIME limits to the public starter.
- `transcribe_voice`: preserve as an optional adapter; replace the private absolute
  script default with a repository-owned script and a clear disabled state.
- `outbound_ipc.py`: preserve the allowlisted path concept. Simplify the first public
  version unless a separate host worker is necessary for Codex sandbox boundaries.

## Rewrite rather than copy

- Main orchestration in `bridge.py` currently mixes Telegram polling, approvals,
  publishing, swarm ingress and business tools. The starter needs a small runtime
  with dependency-injected Telegram/Codex/media transports.
- Installer scripts are tied to `germiona-bridge`, `hormozi`, `/root/.claude-lab`
  and existing secret files. Build a generic per-agent installer with an explicit
  instance name and a non-root service account.
- Logging currently contains Germiona-specific event names and some legacy behavior.
  Define a generic redacted audit schema before porting.

## Exclude from the starter core

- `lms_tools.py`, `lms_ipc.py`, `lms_request.py`.
- `timeweb_tools.py` and `publish_workflow.py`.
- ChatPlace approval behavior and trusted ChatPlace elicitation.
- Gbrain swarm webhook/gateway and agent-specific identities.
- Real owner IDs, chat IDs, email addresses, domains, SSH material and API keys.

These can become separately reviewed extensions after the base engine is stable.

## Risks found

1. Current `bridge.py` is a large mixed-responsibility module; copying it would teach
   students a fragile architecture and accidentally retain private integrations.
2. Two Telegram pollers using the same bot token can conflict. Installer must verify
   bot uniqueness and stop before replacing an active unknown poller.
3. Codex authorization is user-scoped while systemd runs under a service user. The
   clean-server test must prove the exact authorization and file ownership flow.
4. Arbitrary outbound paths can leak server files. Only workspace/attachments/output
   roots may be sent, with realpath containment and regular-file checks.
5. Media can exhaust disk or memory. Public starter needs size, count and retention
   limits that the current private bridge does not expose clearly.
6. Dynamic MCP write approvals must default to denied. No broad auto-approval list
   belongs in the starter.

## Decision

Do not publish the current private bridge as-is. Extract its proven protocols behind
smaller interfaces, reproduce them test-first, and keep business integrations in an
extension layer. This preserves the working design while preventing secrets and
private administration capabilities from entering the student repository.

