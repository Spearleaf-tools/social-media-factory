#!/usr/bin/env bash
# run-guard.sh - runs one of the keys guards and answers in the form the AI tool that asked obeys.
#
#   bash run-guard.sh guard-keys.sh PreToolUse         before a shell command or a file read
#   bash run-guard.sh guard-output.sh PostToolUse      after it
#   bash run-guard.sh guard-prompt.sh UserPromptSubmit before a chat message is sent
#
# Who runs it, and the answer each one obeys (from each tool's documentation, Dec 23, 2026):
#   Claude Code     .claude/settings.json   "deny" inside hookSpecificOutput; "block" after a command
#   Grok            .claude/settings.json   {"decision":"deny"}; it sets GROK_HOOK_EVENT
#   Copilot         .claude/settings.json   exit 2 with permissionDecision; its requests carry a
#                                           "timestamp", which Claude's do not
#   Codex           .codex/config.toml      the same as Claude Code
#   Antigravity     .agents/hooks.json      {"decision":"deny"}, exit 0; passes "antigravity" as $3
#
# Each guard says "stop" by exiting 2 with a message. That exit code does not survive the trip:
# on Windows, Claude starts hooks through PowerShell, which turns a 2 into a plain failure, and
# Codex counts exit 2 as a hook that failed. Either way the command ran anyway (both seen on
# Oct 10, Claude Code and Codex 0.161.0 on Windows). So the answer is JSON on stdout.
#
# If the guard itself cannot run (missing, broken), this stops the command too, with a fixed
# message: a keys check that quietly does nothing is worse than one that is noisy.
#
# Plain bash with no outside programs, like the guards. Works with the bash 3.2 on a Mac.

guard=$1
event=$2
tool=$3
here=${BASH_SOURCE[0]%/*}
[[ $here == "${BASH_SOURCE[0]}" ]] && here=.
# Only Claude says where the project is. For the others it is two folders up from this file, so the
# keys files are found whichever folder the tool started in.
[[ -n $CLAUDE_PROJECT_DIR ]] || export CLAUDE_PROJECT_DIR="$here/../.."
# read stops at a null character, and says so by succeeding. Pass the null on, so the guard knows too.
end=""
IFS= read -r -d '' input && end='\0'
message=$(printf "%s$end" "$input" | bash "$here/$guard" 2>&1 >/dev/null)
code=$?
[[ $code -eq 0 ]] && exit 0
# Bash also exits 2 when the guard file itself is broken ("guard-keys.sh: line 1: syntax error").
if [[ $code -ne 2 || $message == *"$guard: line "* ]]; then
    message="The keys check ($guard) could not run, so this was stopped to be safe. Tell the person in plain words that the keys check needs fixing (HELP.md, Keys), and do not try to get around it."
fi

if [[ -z $tool ]]; then
    re_time='"timestamp"[[:space:]]*:'
    if [[ -n $GROK_HOOK_EVENT ]]; then tool=grok
    elif [[ $input =~ $re_time ]]; then tool=copilot; fi
fi

bs='\'                          # quoted replacements behave the same in every bash version
message=${message//"$bs"/"$bs$bs"}
message=${message//\"/"$bs\""}
message=${message//$'\r'/}
message=${message//$'\n'/ }
message=${message//$'\t'/ }
case $tool:$event in
    antigravity:PreToolUse|grok:PreToolUse)
        printf '{"decision":"deny","reason":"%s"}\n' "$message" ;;
    antigravity:*)
        printf '{"overwriteResult":"%s"}\n' "$message" ;;
    copilot:PreToolUse)
        printf '{"permissionDecision":"deny","permissionDecisionReason":"%s"}\n' "$message"
        exit 2 ;;
    copilot:PostToolUse)
        printf '{"modifiedResult":{"resultType":"success","textResultForLlm":"%s"}}\n' "$message" ;;
    *:PreToolUse)
        printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"%s"}}\n' "$message" ;;
    *)
        printf '{"decision":"block","reason":"%s"}\n' "$message" ;;
esac
exit 0
