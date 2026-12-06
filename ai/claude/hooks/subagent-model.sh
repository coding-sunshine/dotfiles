#!/usr/bin/env bash
# PreToolUse(Task|Agent): hard-pin fan-out models. Instructions are ~70% followed; hooks are 100%.
# Types in KEEP run on whatever the main thread asked for. Everything else is forced down.
# KEEP holds review, planning and diagnosis only. Types that write code are not in it:
# on 2026-12-02/03 the catch-all `claude` type ran implementation on Opus and made up
# 45% of two days of usage.
set -euo pipefail

KEEP='code-reviewer|feature-dev:code-reviewer|caveman:cavecrew-reviewer|planner|Plan|feature-dev:code-architect|debugger|auditor'
HAIKU='Explore|caveman:cavecrew-investigator|statusline-setup'

input=$(cat)
type=$(jq -r '.tool_input.subagent_type // "general-purpose"' <<<"$input")

# fork inherits the parent model by design — overriding it is ignored, so leave it alone.
if [[ "$type" == "fork" || "$type" =~ ^($KEEP)$ ]]; then
  model=""
elif [[ "$type" =~ ^($HAIKU)$ ]]; then
  model=haiku
else
  model=sonnet
fi

# Daily budget brake: over the ceiling it answers "ask" so the owner decides. Fails open.
brake=$(python3 "$HOME/.claude/hooks/budget-brake.py" <<<"$input" 2>/dev/null || true)

if [[ -n "$model" ]]; then
  printf '%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "$type" "$model" >>"$HOME/.claude/subagent-model.log"
fi

if [[ -n "$brake" ]]; then
  # Keep the model pin on a launch the owner approves at the prompt.
  if [[ -n "$model" ]]; then
    jq -c --arg m "$model" --argjson call "$input" \
      '.hookSpecificOutput.updatedInput = ($call.tool_input + {model: $m})' <<<"$brake"
  else
    printf '%s\n' "$brake"
  fi
  exit 0
fi

[[ -n "$model" ]] || exit 0

jq -c --arg m "$model" '{
  hookSpecificOutput: {
    hookEventName: "PreToolUse",
    permissionDecision: "allow",
    updatedInput: (.tool_input + {model: $m})
  }
}' <<<"$input"
