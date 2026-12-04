# Verify: API keys out of the Codex config, plugin current in Codex and Antigravity

## What to do

Check that the setup changes of 4 December 2026 landed, and finish what is still open. Do not print key values in any command output.

## Key context

- The OpenAI and Gemini API keys are in the macOS Keychain (services `openai-api-key` and `gemini-api-key`). Esther was asked to run `zsh /private/tmp/claude-501/s/504463773307/scratchpad/move-api-keys.sh` in a terminal: it adds Keychain lines to `~/.zshenv`, checks that a clean shell gets both keys, then removes them from `~/.codex/config.toml` and `~/.codex/config.toml.before-design-workspace-20261026`. Her `danger-guard.py` hook blocks agents from writing shell profiles, so do not write `~/.zshenv` yourself. Check (names only, with `grep -c`) whether the keys are gone from both config files and whether `~/.zshenv` has the lines. If not, ask her to run the script; the scratchpad may have been cleared, in which case recreate it from this description.
- Both keys appeared in a conversation transcript, so Esther should rotate them at OpenAI and Google, then update each with `security add-generic-password -U -a "$USER" -s openai-api-key -w` (same for `gemini-api-key`). Ask whether that is done.
- The command-module plugin gained a `/prompts` skill and a longer wrap-up (commit `8c51a21`, pushed). Codex installs the plugin from GitHub: check that `~/.codex/plugins/cache/command-module/command-module/0.1.0/skills/prompts/SKILL.md` exists after Codex refreshed, and tell Esther how to refresh it if not.
- Antigravity's copy `~/.gemini/config/plugins/command-module/` was refreshed (backup at `~/.gemini/command-module-backup-2026-10-25`), and both sync hooks (`~/.claude/hooks/sync-command-module-skills.sh`, `~/.codex/hooks/sync-command-module-skills.sh`) now mirror edits there too. Confirm Antigravity lists 54 command-module skills; delete the backup once it does.

## Out of scope

- Automatic wrap-ups in Codex: that is missioncontrol:T115 with its own prompt.
- Landing the slim plugin branch: command-module:T032.
