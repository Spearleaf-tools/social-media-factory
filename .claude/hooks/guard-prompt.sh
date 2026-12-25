#!/usr/bin/env bash
# guard-prompt.sh - stops a message that holds a key before it is sent to the AI.
#
# Tools that read .claude/settings.json run this, through run-guard.sh, on every message the person
# sends (UserPromptSubmit). Exit 2 blocks the message: it never reaches the AI, and the reason
# below is shown to the person only. Codex and Antigravity are not wired to it.
#
# Why it exists: a key pasted into the chat by mistake has already left the computer, and the
# only fix is to replace it at the service, which takes time. This catches it first.
#
# Honest limits: it recognises keys and tokens (known beginnings, long random strings, a
# NAME=value line from keys.env). An ordinary password ("Fluffy2024") looks like normal words
# and cannot be told apart reliably, so the rule "keys go in keys.env, never in the chat" still
# matters.
#
# Plain bash with no outside programs, like guard-keys.sh, so it is quick on Windows too.

IFS= read -r -d '' input

# The message itself, still JSON-escaped. Fall back to the whole request if it can't be found.
re_prompt='"prompt"[[:space:]]*:[[:space:]]*"(([^"\\]|\\.)*)"'
if [[ $input =~ $re_prompt ]]; then msg=${BASH_REMATCH[1]}; else msg=$input; fi

block() {
    echo "Not sent: $1. Keys and passwords never go in the chat. To add a key, say" \
         "\"open my keys file\" and paste it there yourself. If this was a false alarm, send the" \
         "message again without the long code." >&2
    exit 2
}

# Keys that announce themselves by how they begin. sk- counts only where a word can start (desk-setup-ideas is no
# key); a letter right before it may also be the end of an escape such as \n.
re='apify_api_[A-Za-z0-9]{20,}|sk_[A-Za-z0-9]{30,}|sk-ant-[A-Za-z0-9_-]{20,}|sk-proj-[A-Za-z0-9_-]{30,}'
re="$re|"'(^|[^A-Za-z]|\\[nrtbf]|\\u[0-9A-Fa-f]{4})sk-[A-Za-z0-9_-]{30,}'
[[ $msg =~ $re ]] && block "it looks like it holds a service key"
re='gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|xox[abprs]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{35}'
[[ $msg =~ $re ]] && block "it looks like it holds an access token"
# Web addresses that are a key in themselves: whoever has one can post with it.
re='[0-9]{8,10}:AA[A-Za-z0-9_-]{33}|(hooks\.slack|discord|discordapp)\.com/(services|api/webhooks)/[A-Za-z0-9]'
[[ $msg =~ $re ]] && block "it looks like it holds an address that works as a key"
re='-----BEGIN[A-Z ]*PRIVATE KEY-----'
[[ $msg =~ $re ]] && block "it holds a private key"

shopt -s nocasematch
# A line copied from keys.env, or a password written out.
re='(METRICOOL_USER_TOKEN|METRICOOL_USER_ID|ELEVENLABS_API_KEY|APIFY_API_TOKEN|OPENAI_API_KEY|INSTAGRAM_EDITS_ADDRESS|INSTAGRAM_EDITS_KEY|[A-Z_]*(SECRET|TOKEN|API_KEY))[[:space:]]*[=:][[:space:]]*[^[:space:]\\]{8,}'
[[ $msg =~ $re ]] && block "it looks like a line from a keys file"
re='(password|passwd|passcode)[[:space:]]*[:=][[:space:]]*[^[:space:]\\]{4,}'
[[ $msg =~ $re ]] && block "it looks like it holds a password"
shopt -u nocasematch

# A long random-looking string: 32+ letters, digits, - or _, mixing capitals, small letters and
# digits. Commit ids, colours and the like use small letters only, so they pass. Two everyday things look
# the same and pass too: the part of a web address after the site's name (a Google Docs link is one long
# code), unless it is handed over as a key, and a name made of whole words (Episode_12_FINAL_with_Maria).
holds_code() {   # $1 = text
    local rest=$1 tok part words re='[A-Za-z0-9_-]{32,}' re_word='^([A-Z]?[a-z]{0,14}|[A-Z]{1,14}|[vV]?[0-9]{1,8})$'
    while [[ $rest =~ $re ]]; do
        tok=${BASH_REMATCH[0]}
        rest=${rest#*"$tok"}
        [[ $tok =~ [[:upper:]] && $tok =~ [[:lower:]] && $tok =~ [[:digit:]] ]] || continue
        words=1
        for part in ${tok//[-_]/ }; do [[ $part =~ $re_word ]] || words=""; done
        [[ -n $words ]] || return 0
    done
    return 1
}
re_link='[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(:[0-9]+)?([/?#][A-Za-z0-9._~:/?#@!$&()*+=%-]*)'
# How a link hands a key over: token=..., api-keys:..., /key/..., ?k=..., also with = : spelled %3D %3A.
re_handed='(key|token|secret|auth|pass|pwd|sig|code|jwt|bearer|cred|sess)[a-z0-9_.%-]*(=|:|%3D|%3A)([^&#]*)'
re_handed="$re_handed"'|[?&#;](k|sid|pat)=([^&#]*)|/(api[-_]?)?(key|token|secret|reset|hook|webhook)s?/([^#]*)|[?#]([a-z0-9_-]{32,})([&#]|$)'
set -f                                  # never expand a * from the message against real files
for rest in $msg; do                    # one word at a time: neither a link nor a code has a space in it
    [[ ${#rest} -ge 32 ]] || continue
    kept=""
    while [[ $rest =~ $re_link ]]; do
        link=${BASH_REMATCH[0]}
        inside=${BASH_REMATCH[3]}
        kept="$kept${rest%%"$link"*}${link%"$inside"} "
        rest=${rest#*"$link"}
        shopt -s nocasematch
        while [[ $inside =~ $re_handed ]]; do
            kept="$kept${BASH_REMATCH[3]} ${BASH_REMATCH[5]} ${BASH_REMATCH[8]} ${BASH_REMATCH[9]} "
            inside=${inside#*"${BASH_REMATCH[0]}"}
        done
        shopt -u nocasematch
    done
    holds_code "$kept$rest" && block "it holds a long code that looks like a key or token"
done

exit 0
