#!/usr/bin/env bash
# guard-keys.sh - stops a shell command, or a file read, that would show a key, before it runs.
#
# The person's AI tool runs this through run-guard.sh (which lists the tools and how each is wired).
# It reads the tool's request on stdin and exits 2 to block it.
#
# Why it exists: settings.json already stops Claude's own file tools from opening keys.env,
# but a shell command (cat keys.env, a Python one-liner, printing the environment) went
# around that, and only the written rule in AGENTS.md stood in the way. Other tools may not obey
# that part of settings.json, so the file a reading tool names is checked here too.
#
# Honest limits: this is a word check, so it stops accidents and plain attempts, not a
# determined trick. The Social Media Factory still has to read keys.env to work, and nothing here
# changes that. keys.py keeps its own promise never to print a key. Known ways past it, written
# down on purpose: building the file name from pieces at run time ($p='ke'+'ys.env'), a script
# file that reads the keys and is then run, copying or zipping the folder, and Python started in
# ways this check does not recognise. guard-output.sh is the second line: it notices a key that
# shows up in a command's output anyway.
#
# Plain bash with no outside programs: it runs before every command, and on Windows each
# extra program costs about half a second. Works with the bash 3.2 that ships on a Mac.
# .gitattributes keeps this file's line endings plain, because a hook that cannot run lets
# the command through.

# Bash cannot hold a null character: read stops at one, and says so by succeeding.
IFS= read -r -d '' input && null=1 || null=""
shopt -s nocasematch
set -f      # never expand a * from the command against real files here

block() {   # $1 = why; $2 = a last line, if there is one
    echo "Blocked to keep keys private: $1. Never read, print or search keys.env, .env files or" \
         "the environment. To see which keys are set, run factory.py status. To add a key, open" \
         "keys.env in the person's editor (Mac: open -t keys.env, Windows: notepad keys.env) and" \
         "let them paste it." >&2
    [[ -n $2 ]] && echo "$2" >&2
    exit 2
}

# ${text//PATTERN/WITH} in the Mac's bash 3.2 gets slower with about the cube of the length (minutes
# on 8,000 characters), so text of any length is changed a short piece at a time. Sets $out.
# $1 = text, $2 = pattern, $3 = with, $4 = how many characters the pattern matches (always the same).
swap() {
    local rest=$1 piece cut
    out=""
    while [[ ${#rest} -gt 100 ]]; do
        cut=100     # moved along when a match lies across it, so no match is ever cut in two
        while [[ $4 -gt 1 && ${rest:cut-$4+1:2*$4-2} == *$2* ]]; do cut=$((cut + 1)); done
        piece=${rest:0:cut}
        rest=${rest:cut}
        out=$out${piece//$2/"$3"}
    done
    out=$out${rest//$2/"$3"}
}
bare() {   # $1 = a word; sets $out to it without its quotes
    swap "$1" '\\"' "" 2
    swap "$out" "[\"']" "" 1
}

# What the tool is about to do, still JSON-escaped: a shell command ("command", or "CommandLine" in
# Antigravity), or else the file or file pattern a reading tool names. Fall back to the whole
# request if neither can be found.
re_cmd='"(command|CommandLine)"[[:space:]]*:[[:space:]]*"(([^"\\]|\\.)*)"'
re_path='"(path|file_path|filePath|target_file|AbsolutePath|glob|include)"[[:space:]]*:[[:space:]]*"(([^"\\]|\\.)*)"'
paths=()
if [[ $input =~ $re_cmd ]]; then
    cmd=${BASH_REMATCH[2]}
else
    rest=$input
    while [[ $rest =~ $re_path ]]; do
        paths+=("${BASH_REMATCH[2]}")
        rest=${rest#*"${BASH_REMATCH[0]}"}
    done
    if [[ ${#paths[@]} -gt 0 ]]; then cmd="${paths[*]}"; else cmd=$input; fi
fi
# The check slows down as a command grows, and a tool gives up on it after 30 seconds. At this length
# it takes about 3 seconds on a busy Mac, and about 11 on the worst text we could make.
if [[ ${#paths[@]} -eq 0 && ${#cmd} -gt 16000 ]]; then
    block "this command is too long to check" "Put the script in a file and run the file."
fi
# What follows a null character may be hidden from this check, or from the shell. In JSON it is
# \u0000; an even number of backslashes before the u is only text about one.
re='(^|[^\\])(\\\\)*\\u0000'
[[ -n $null || $cmd =~ $re ]] && block "there is a null character in this, which can hide what comes after it. Send it again without that character"
# Some tools write & < > ' in JSON as \u0026 and so on. Read them as what they are.
swap "$cmd" '\\u0026' "&" 6
swap "$out" '\\u003c' "<" 6
swap "$out" '\\u003e' ">" 6
swap "$out" '\\u0027' "'" 6
cmd=$out

# The one thing people need: opening keys.env in their own editor to paste a key in, exactly
# as the setup workflow says (on a Mac `open -t keys.env`, on Windows `notepad keys.env`).
# Nothing else may ride along, so no ; & | < > $ or backticks.
re_editor='^[[:space:]]*(open -t|notepad(\.exe)?)[[:space:]]+(\\")?[^";&|<>$`]*keys\.env(\\")?[[:space:]]*$'
[[ ${#paths[@]} -eq 0 && $cmd =~ $re_editor ]] && exit 0

# The example files hold no keys, so mentioning them is fine.
swap "$cmd" keys.env.example "" 16
swap "$out" .env.example "" 12
check=$out

re='keys\.env';                                         [[ $check =~ $re ]] && block "this command names keys.env"
re='(^|[^[:alnum:]_])\.env([^[:alnum:]_]|$)';           [[ $check =~ $re ]] && block "this command names a .env file"

# The keys files a pattern must not be able to pick: the usual names, plus every .env.* file
# that really is in the folder (so .env.staging counts too).
keyfiles="keys.env .env .env.local .env.production .env.development .env.staging .env.test"
set +f
for file in "${CLAUDE_PROJECT_DIR:-$PWD}"/.env.*; do
    [[ -f $file && $file != *.example ]] && keyfiles="$keyfiles ${file##*/}"
done
set -f

# --- A reading tool: its file was checked by name above. Now a pattern (*.env, *.{env,txt}).
pick() {   # $1 = a file pattern; blocks when it fits a keys file. {a,b} is tried one choice at a time.
    local base before choices after name choice re_choice='^([^{}]*)\{([^{}]*)\}(.*)$'
    if [[ $1 =~ $re_choice ]]; then
        before=${BASH_REMATCH[1]}
        choices=${BASH_REMATCH[2]},
        after=${BASH_REMATCH[3]}
        while [[ -n $choices ]]; do
            choice=${choices%%,*}
            choices=${choices#*,}
            pick "$before$choice$after"
        done
        return
    fi
    base=${1//\\//}
    base=${base##*/}
    for name in $keyfiles; do
        # shellcheck disable=SC2053  # the right-hand side is a pattern on purpose
        [[ $name == $base ]] && block "this file pattern could pick out a keys file ($1)"
    done
}
if [[ ${#paths[@]} -gt 0 ]]; then
    for word in "${paths[@]}"; do pick "$word"; done
    exit 0
fi

re='printenv|/proc/[^[:space:]]*/environ';              [[ $check =~ $re ]] && block "this command prints the environment"
re='(^|[;&|(`[:space:]])(env|set|export -p|declare -[a-z]*[px][a-z]*)[[:space:]]*($|[;&|)`])'
                                                        [[ $check =~ $re ]] && block "this command prints the environment"
re='(get-childitem|gci|ls|dir|get-item)[[:space:]]+env:'; [[ $check =~ $re ]] && block "this command lists the environment"
re='getenvironmentvariable|os\.environ|os\.getenv|process\.env'
                                                        [[ $check =~ $re ]] && block "this command reads the environment"
re='(\$|%|env:)\{?(METRICOOL_USER_TOKEN|METRICOOL_USER_ID|ELEVENLABS_API_KEY|APIFY_API_TOKEN|OPENAI_API_KEY|INSTAGRAM_EDITS_ADDRESS|INSTAGRAM_EDITS_KEY)'
                                                        [[ $check =~ $re ]] && block "this command reads a key"
re='doppler[[:space:]]+(secrets|run|download)';         [[ $check =~ $re ]] && block "this command reads keys from Doppler"

# --- The Social Media Factory's own key reader, from Python started on the command line. factory.py itself
# never needs it spelled out, so a one-liner that names it is reaching for the keys.
re_py='(^|[^[:alnum:]_])(i?python[0-9.]*|py)(\.exe)?[[:space:]]+(-[[:alpha:]]*c|-([[:space:]]|$)|<<)|<<'
re='smf\.keys|from[[:space:]]+smf[[:space:]]+import[^;|&]*keys|parse_env_file|KEYS_FILE'
[[ $check =~ $re_py && $check =~ $re ]] && block "this command uses the Social Media Factory's key reader"

# --- Wildcards and brace patterns that could pick a keys file without spelling its name
# (cat keys.e*, type .\k*.env, cat ke{ys,x}.e{nv,xt}). A {a,b} group is treated as "anything",
# so nothing is ever expanded here. A word with no wildcard is left to the checks above.
# Quoted text is never turned into file names by bash, and it is often program text or a search
# pattern (python -c "print(2 * 3)", rg '.*' smf), so it is set aside, except in a command that
# expands wildcards even in quotes (PowerShell's Get-Content and kin). Decided per command, so in
# rg '.*' smf | cat the quoted pattern still belongs to rg. `unq` is the command with every quoted
# character turned into a space (same length, so a position means the same in both).
unq=""
q=""
n=${#check}
[[ $n -gt 4000 ]] && unq=$check            # very long: keep the quotes, which only checks more
# The command is still JSON-escaped here: a shell backslash is \\ and a shell " is \", so the
# shell's own \" is \\\". An escaped character is never a quote.
i=0
while [[ $n -le 4000 && $i -lt $n ]]; do
    c=${check:i:1}
    two=${check:i:2}
    four=${check:i:4}
    if [[ -z $q ]]; then
        if [[ $four == '\\\"' || $four == '\\\\' ]]; then unq="$unq    "; i=$((i + 4)); continue
        elif [[ $two == '\\' ]]; then unq="$unq  ${check:i+2:1}"; i=$((i + 3)); continue
        elif [[ $c == "'" ]]; then q=s; unq="$unq "
        elif [[ $two == '\"' ]]; then q=d; unq="$unq  "; i=$((i + 1))
        else unq="$unq$c"; fi
    elif [[ $q == s ]]; then
        [[ $c == "'" ]] && q=""
        unq="$unq "
    else
        if [[ $four == '\\\"' || $four == '\\\\' ]]; then unq="$unq    "; i=$((i + 4)); continue
        elif [[ $two == '\"' ]]; then q=""; unq="$unq  "; i=$((i + 1))
        elif [[ $two == '\\' ]]; then unq="$unq  "; i=$((i + 1))
        else unq="$unq "; fi
    fi
    i=$((i + 1))
done
re_ps_files='^[[:space:]]*(get-content|gc|type|cat|copy-item|cp|move-item|mv|select-string|sls|get-item|gi|import-csv|more)([[:space:]]|$)'
pat=""
start=0
parts="$unq;"       # the ; ends the last part, so every part ends in one
IFS=';|&'
for part in $parts; do
    len=${#part}
    # The command's name is read with its quotes taken off (PowerShell: & 'Get-Content' ...).
    swap "${check:start:len}" "[\"'\\\\]" "" 1
    [[ $out =~ $re_ps_files ]] && part=${check:start:len}
    pat="$pat $part"
    start=$((start + len + 1))
done
# A pattern that only leaves files OUT of a search (--exclude=*env*) is not picking one.
re_exclude='--exclude(-dir)?=[^[:space:]]*'
rest=$pat
pat=""
while [[ $rest =~ $re_exclude ]]; do
    before=${rest%%"${BASH_REMATCH[0]}"*}
    pat="$pat$before "
    rest=${rest:${#before}+${#BASH_REMATCH[0]}}
done
# Each } closes the nearest { before it, and that group becomes a *. A } with no { stays.
parts="$pat$rest}"
pat=""
first=1
IFS='}'
for part in $parts; do
    if [[ -z $first ]]; then
        case $pat in *\{*) pat="${pat%\{*}*" ;; *) pat="$pat}" ;; esac
    fi
    first=""
    pat="$pat$part"
done
IFS=$' \t\n'
swap "$pat" '\\"' " " 2
swap "$out" "[\"'\`;|&<=,]" " " 1
# > ( and ) end a word too: (cat keys.e*) hands bash keys.e*. Each word is also judged whole, because
# splitting k[e(]ys.env would hide it.
whole=$out
swap "$out" "[>()]" " " 1
for word in $whole $out; do
    case $word in *\**|*\?*|*\[*) ;; *) continue ;; esac
    swap "$word" '\\' / 1
    base=${out##*/}
    [[ -n $base ]] || continue
    for name in $keyfiles; do
        # shellcheck disable=SC2053  # the right-hand side is a pattern on purpose
        [[ $name == $base ]] || continue
        # Only for "anything at all" beside brackets, as in inline code; never for keys.e* and the like.
        note=""
        [[ $base != *[!*.?]* && $check == *[{}\(\)]* ]] &&
            note="If this is a script that does not touch a keys file, put the script in a file and run the file."
        block "a wildcard in this command could pick out a keys file ($word)" "$note"
    done
done

# --- Searching the whole folder: a recursive search with no folder named, or aimed at the
# folder itself, reads keys.env too. Naming the folders to search (smf tests) is fine. rg skips
# keys files by itself (they are git-ignored) unless told not to; git grep only reads tracked
# files unless told otherwise.
broad() {   # $1 = a search target; true when it means "this whole folder" or more
    local t
    swap "$1" '\\' / 1
    t=$out
    while [[ $t == *//* ]]; do t=${t//\/\///}; done
    while [[ $t == ?*/ ]]; do t=${t%/}; done
    case $t in
        .|..|../*|*/..|~*|/*|[A-Za-z]:*|\$*|\*) return 0 ;;
    esac
    return 1
}
excluded() {   # the command itself leaves keys files out of the search
    local x
    for x in $seg; do
        bare "$x"; x=$out
        case $x in --exclude=*) ;; *) continue ;; esac
        x=${x#*=}
        [[ keys.env == $x && .env == $x ]] && return 0
    done
    return 1
}
search_block() {
    block "this searches the whole folder, keys files included. Name the folders to search instead, for example: rg <word> smf tests"
}
swap "$check" "[;&|]" $'\n' 1
segs=$out
recursive_listing=""
re_list='(^|[[:space:]])(get-childitem|gci|dir|ls)[[:space:]]'
re_rec='(^|[[:space:]])-(r|recurse|s)([[:space:]]|$)'
re_sls='(^|[[:space:]])(select-string|sls)([[:space:]]|$)'
if [[ $check =~ $re_sls ]]; then
    while IFS= read -r seg; do
        if [[ " $seg " =~ $re_list && " $seg " =~ $re_rec ]]; then
            recursive_listing=1
            targets=()
            skip=""
            for w in $seg; do
                bare "$w"; w=$out
                if [[ -n $skip ]]; then skip=""; [[ $prev == -path || $prev == -literalpath ]] && targets+=("$w"); continue; fi
                case $w in
                    get-childitem|gci|dir|ls) ;;
                    -path|-literalpath|-filter|-include|-exclude|-depth) skip=1; prev=$w ;;
                    -*) ;;
                    *) targets+=("$w") ;;
                esac
            done
            [[ ${#targets[@]} -eq 0 ]] && search_block
            for w in "${targets[@]}"; do broad "$w" && search_block; done
        fi
    done <<< "$segs"
fi
while IFS= read -r seg; do
    words=()
    for w in $seg; do bare "$w"; words+=("$out"); done
    [[ ${#words[@]} -gt 0 ]] || continue
    # Words that only start another command (command grep, sudo grep, xargs grep, NAME=value grep).
    while [[ ${#words[@]} -gt 1 ]]; do
        case ${words[0]##*/} in
            command|builtin|exec|time|nice|nohup|sudo|doas|xargs|*=*) words=("${words[@]:1}") ;;
            *) break ;;
        esac
    done
    verb=${words[0]##*/}
    verb=${verb%.exe}
    if [[ $verb == git && ${words[1]} == grep ]]; then
        verb="git grep"; words=("${words[@]:1}")
    fi
    recursive=""
    case $verb in
        grep|egrep|fgrep|zgrep)
            for w in "${words[@]:1}"; do
                case $w in --recursive|--dereference-recursive|-d) recursive=1 ;; --*) ;; -*[rR]*) recursive=1 ;; esac
            done ;;
        ack|ack-grep) recursive=1 ;;
        rg)
            for w in "${words[@]:1}"; do
                case $w in --no-ignore*|-u|-uu|-uuu|--unrestricted) recursive=1 ;; esac
            done ;;
        findstr)
            for w in "${words[@]:1}"; do case $w in /s|/S) recursive=1 ;; esac; done ;;
        "git grep")
            for w in "${words[@]:1}"; do case $w in --no-index|--untracked) recursive=1 ;; esac; done ;;
    esac
    [[ -n $recursive ]] || continue
    excluded && continue
    # The first plain word is what to look for (unless -e or -f gave it); the rest are where.
    targets=()
    have_pattern=""
    skip=""
    for w in "${words[@]:1}"; do
        if [[ -n $skip ]]; then skip=""; continue; fi
        case $w in
            -e|-f|--regexp|--file) have_pattern=1; skip=1 ;;
            -m|-A|-B|-C|-d|-D|-g|-t|-T|-j|--glob|--iglob|--type|--type-not|--max-count|--max-depth|--threads|            --exclude|--exclude-dir|--include|--context|--after-context|--before-context|--label|            --binary-files|--devices|--directories) skip=1 ;;
            -*|/*) [[ $verb == findstr ]] || [[ $w == -* ]] || targets+=("$w") ;;
            *) if [[ -z $have_pattern ]]; then have_pattern=1; else targets+=("$w"); fi ;;
        esac
    done
    [[ ${#targets[@]} -eq 0 ]] && search_block
    for w in "${targets[@]}"; do broad "$w" && search_block; done
done <<< "$segs"

exit 0
