"""Claude Code PreToolUse guards for the global CLAUDE.md delivery rules.

  bash    (matcher Bash) commit hygiene, remote/delivery operations, CodeGraph lifecycle,
          worktrees under temporary directories, recursive deletes outside the project,
          git commands that discard work.
  backup  (matcher Edit|Write|MultiEdit|NotebookEdit) timestamped backup of global agent
          configuration before the first edit of each file in a session.

Codex (~/.codex/hooks.json): `bash --codex` drops "ask" results, which Codex rejects; the
prompt cases live in ~/.codex/rules/default.rules. `backup` also reads apply_patch input.
Copilot starts a shell per hook, so `bash --copilot` does both jobs in one process. Its matcher
skips the tools with nothing to check here: reads, searches, questions, todos, subagent launches.

Run with `selftest` to check the rules. Fails closed: any unexpected error denies the action.
Limit: Bash commands that write global config (sed -i, redirects) are not backed up."""
import functools
import json
import os
import posixpath
import re
import shutil
import sys
import time
from pathlib import Path

HOME = Path.home()
VSCODE_ROOTS = [HOME / 'Library/Application Support/Code/User', HOME / '.config/Code/User',
                HOME / 'AppData/Roaming/Code/User']
CONFIG_ROOTS = [HOME / '.claude', HOME / '.codex', HOME / '.agents', HOME / '.copilot', *VSCODE_ROOTS]
VSCODE_CONFIG = {'prompts', 'settings.json', 'mcp.json'}
COPILOT_CONFIG = {'agents', 'skills', 'hooks', 'instructions', 'config.json', 'settings.json',
                  'copilot-instructions.md', 'mcp-config.json'}
RUNTIME_DIRS = {'projects', 'file-history', 'cache', 'sessions', 'debug', 'backups',
                'shell-snapshots', 'paste-cache', 'session-env', 'todos', 'plugins',
                'downloads', 'ide', 'statsig', 'telemetry', 'history.jsonl',
                'archived_sessions', '.tmp', 'log', 'attachments', 'worktrees'}  # Codex
BACKUP_DIR = HOME / '.claude' / 'backups'

# A command segment starts at the beginning or after a shell separator.
# The value of an assignment is possessive (\S++): it never gives characters back. A run of thousands of `x=$(`
# with no space is still quadratic, because every `(` is a place where a command can start.
SEG = r'(?:^|[;&|(\n]\s*|\$\(\s*)(?:\w+=\S++\s+)*'
# Global options, incl. -C <path>. A bare -C or -c always takes the next word, so the two branches never overlap:
# with an overlap, `git -c -c -c …` doubled the work with every pair.
GIT = r'git\s+(?:-[Cc]\s+\S+\s+|-(?![Cc]\s)\S+\s+)*'
CONVENTIONAL = re.compile(
    r'^(feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert)(\([^)]+\))?!?: \S')
ATTRIBUTION = re.compile(r'co-authored-by|generated with \[?claude|🤖', re.I)
RSYNC_REMOTE = r'rsync\s[^;&|]*\S+:'
# A plain push waits on the instructions alone. One that rewrites or deletes remote history asks:
# --force*, --delete, --mirror, --prune (git takes any unambiguous prefix, so match the shortest one),
# -f/-d in any short-flag cluster, and +ref or :ref refspecs.
FORCE_PUSH = GIT + (r'''push\b[^;&|\n]*\s["']?(?:--(?:for|de|mi|pru)'''
                    r'''|-[a-zA-Z]*[fd][a-zA-Z]*(?=["'\s]|$)|[+:]\S)''')
# Config that turns a plain-looking push destructive: remote.<name>.mirror or .push, inline (-c) or stored.
PUSH_CONFIG = (r'''(?:(?:git\s+(?:[^;&|\n]*?\s)?-c\s*["']?|''' + GIT + r'''config\s[^;&|\n]*?)'''
               r'''(?i:remote\.[^\s=;&|]+\.(?:mirror|push)\b)|''' + GIT + r'''remote\s+add\s[^;&|\n]*--mirror)''')
# The only form Codex execpolicy sees: the flag as the first argument (see codex.rules).
CODEX_FORCE_PUSH = r'git\s+push\s+(?:--force|--force-with-lease|--force-if-includes|--delete|--mirror|--prune|-f|-d)(?=\s|$)'
REMOTE = [
    (r'(?:ssh|scp|sftp|mosh)\s', 'conexión remota'),
    (RSYNC_REMOTE, 'transferencia remota con rsync'),
    (FORCE_PUSH, 'git push que reescribe o borra historia remota'),
    (PUSH_CONFIG, 'configurar un push que reescribe o borra historia remota'),
    (r'gh\s+pr\s+(?:create|merge|close|ready|comment|review)\b', 'operación de PR en GitHub'),
    (r'gh\s+(?:release\s+create|repo\s+(?:create|delete)|workflow\s+run)\b', 'operación en GitHub'),
    (r'(?:npm|pnpm|yarn)\s+publish\b', 'publicación de paquete'),
    (r'(?:wrangler\s+(?:deploy|pages\s+deploy)|vercel(?:\s|$)|netlify\s+deploy|fly\s+deploy)',
     'deploy'),
]
# Credential files, matched on a normalized command (quotes dropped, every home spelling -> ~).
# Private keys, globs and the bare ~/.ssh folder are denied; public keys and config stay readable.
CREDENTIAL = re.compile(
    r'~/(?:\.ssh(?:/(?:id_[\w-]+|[^\s/]*_key|[^\s/]*\.pem|[^\s/]*[*?\[][^\s/]*)(?![\w.-]*\.pub)'
    r'|/?(?=[\s;&|)]|$))'
    r'|\.aws\b|\.gnupg\b|\.netrc\b|\.git-credentials\b|\.docker/config\.json|\.kube/config\b'
    r'|\.config/gh/hosts\.yml|\.config/gcloud\b|\.codex/auth\.json|\.pi/agent/auth\.json'
    r'|AppData/Roaming/(?:GitHub[^/]*/hosts\.yml|(?:gcloud|gnupg)(?=[/\s;&|)]|$)))', re.I)  # Windows and APFS ignore case
# Commands that use a key or name a path without printing secrets.
USES_KEYS = {'ssh', 'ssh-add', 'ssh-keygen', 'scp', 'sftp', 'kubectl'}
# git prints files in too many ways (diff, blame, archive, config -f, -c helpers, ext::) to deny-list,
# so it gets an allow-list: a credential path may appear only inside a quoted commit/tag/notes/merge/
# stash message, or inside the quoted ssh command of core.sshCommand / GIT_SSH_COMMAND. The guard
# does not parse shell quoting, so it trusts those quotes only in one plain git command: no separators,
# substitutions, expansions, bangs (shell aliases), backslashes in double quotes, or stray quotes.
_GIT = r'''^\s*(?:env\s+)?(?:GIT_SSH_COMMAND=(?:'[^']*'|"[^"]*")\s+)?(?:\S*[\\/])?git(?:\.exe)?'''
PLAIN_GIT = re.compile(_GIT + r'''\s[^;&|\n`$!]*$''', re.I)
# Global options before the subcommand: only pager flags. -C, -c, --git-dir, --exec-path, --config-env and
# the like change the repo or config, or run a program; a bare --namespace would make `commit` its value.
GIT_MESSAGE_CMD = re.compile(_GIT + r'''(?:\s+(?:-[pP]|--no-pager|--paginate))*'''
                             r'''\s+(?:commit|tag|notes|merge|stash)(?=\s|$)''', re.I)  # not commit-tree, merge-file
# -m may follow only -a, -q, -s, -v: in -Fm or -Sm, m is the option's value and the next word a pathspec.
# merge -s takes a strategy, so there the next word is a ref, which git never reads as a file.
# Case matters there; config keys and GIT_SSH_COMMAND ignore it.
GIT_LITERAL = re.compile(r'''(?P<lead>(?:^|\s)(?:(?-i:-[aqsv]*m\s*|--message[=\s]\s*)|-c\s+core\.sshCommand=|'''
                         r'''core\.sshCommand\s+|GIT_SSH_COMMAND=))(?P<value>'[^']*'|"[^"\\]*")''', re.I)
# Only options that cannot run a command, read or write another file, or forward credentials: no -F config,
# -E log, ProxyCommand, known_hosts files, control sockets, or -A/-K/-X/-Y forwarding. git runs this command
# through sh, so values get no shell characters (redirections, globs, quotes, backslashes).
_SSH_VALUE = r'''[\w./@%:+~-]+'''
# Flags are case-sensitive (-c takes a cipher, -I loads a PKCS#11 library); names and -o keywords are not.
SSH_ONLY = re.compile(r'''^(?:\S*[\\/])?(?i:ssh(?:\.exe)?)(?:\s+(?:-i\s*''' + _SSH_VALUE + r'''|-p\s*\d+|-[46aCkqTtVvx]+'''
                      r'''|-o\s*(?i:IdentitiesOnly|IdentityFile|StrictHostKeyChecking|BatchMode|ConnectTimeout'''
                      r'''|Port|User|LogLevel|ServerAliveInterval)=''' + _SSH_VALUE + r'''))+\s*$''')


def strip_git_literals(cmd):
    if not PLAIN_GIT.match(cmd):
        return cmd
    messages = GIT_MESSAGE_CMD.match(cmd)

    def literal(m):
        if 'ssh' in m['lead'].lower():
            return m['lead'] if SSH_ONLY.match(m['value'][1:-1]) else m[0]
        after_dashes = re.search(r'\s--(?:\s|$)', cmd[:m.start()])  # after --, -m and its value are paths
        return m['lead'] if messages and not after_dashes else m[0]
    stripped = GIT_LITERAL.sub(literal, cmd)
    return cmd if re.search(r'''["']''', stripped) else stripped  # a stray quote: trust none of them
KEYCHAIN_SECRET = re.compile(r'(?:^|[\s/;&|(])security\s+(?:find-(?:generic|internet)-password\b.*'
                             r'\s-\w*[wg]\w*|dump-keychain\b.*\s-d)')


def normalize_paths(cmd):
    cmd = re.sub(r'["\'`]', '', cmd).replace('\\', '/')  # Windows separators, and `\.ssh` escapes
    cmd = re.sub(r'/(?:\./)+', '/', re.sub(r'/{2,}', '/', cmd))
    # Git Bash inherits these as plain $APPDATA and $LOCALAPPDATA.
    cmd = re.sub(r'(?i)%LOCALAPPDATA%|\$\{?(?:env:)?LOCALAPPDATA\b\}?', '~/AppData/Local', cmd)
    cmd = re.sub(r'(?i)%APPDATA%|\$\{?(?:env:)?APPDATA\b\}?', '~/AppData/Roaming', cmd)
    # POSIX spellings stay case-sensitive ($home and src/users/ are ordinary names there).
    cmd = re.sub(r'\$\(\s*echo\s+~\s*\)|\$\{?HOME\}?|/Users/[^/\s]+|/home/[^/\s]+'
                 r'|(?i:%USERPROFILE%|%HOMEDRIVE%%HOMEPATH%|\$\{?env:HOMEDRIVE\}?\$\{?env:HOMEPATH\}?'
                 r'|\$\{?env:(?:USERPROFILE|HOME)\b\}?|[a-z]:/Users/[^/]+)', '~', cmd)
    return re.sub(r'/(?:\./)+', '/', re.sub(r'/{2,}', '/', cmd))


def reads_credentials(cmd):
    cmd = normalize_paths(strip_git_literals(cmd))  # literals first: normalizing drops their quotes
    if KEYCHAIN_SECRET.search(cmd):
        return True
    for segment in re.split(r'[;&|\n]+', cmd):
        words =[w for w in segment.split() if not re.match(r'^\w+=', w)]
        while words and words[0] in ('sudo', 'command', 'env', 'exec'):
            words.pop(0)
        name = words[0].rsplit('/', 1)[-1].lower().removesuffix('.exe') if words else ''
        if words and name not in USES_KEYS and CREDENTIAL.search(segment):
            return True
    return False
CODEGRAPH_FORBIDDEN = re.compile(SEG + r'codegraph\s+(uninit|install|uninstall|upgrade)\b')
# What Codex execpolicy prefix rules can match once it unwraps `bash -lc` into plain commands.
PLAIN_SEG = r'(?:^|[;&|\n]\s*)'
# rsync is left out: execpolicy cannot tell host: from a local path, so the hook handles it.
CODEX_PROMPTED = [p.replace(GIT, r'git\s+') for p, _ in REMOTE if p not in (RSYNC_REMOTE, FORCE_PUSH, PUSH_CONFIG)] + [
    CODEX_FORCE_PUSH, r'codegraph\s+index\b']
PATCH_FILE = re.compile(r'^\*\*\* (?:Update|Delete) File: (.+)$', re.M)  # Codex apply_patch
CODEGRAPH_INDEX = re.compile(SEG + r'codegraph\s+index\b')
# Matched on normalize_paths(cmd), so Windows homes and %LOCALAPPDATA% already read ~/AppData/Local.
TMP_ROOT = r'/tmp|/var/tmp|/private/tmp|/private/var/tmp|/(?:private/)?var/folders|~/AppData/Local/Temp|[a-z]:/Windows/Temp'
TMP_WORKTREE = re.compile(SEG + GIT + r'worktree\s+add\s+(?:-\S+\s+(?:[^-\s]\S*\s+)?)*'
                          r'(?:(?:' + TMP_ROOT + r'|\$\{?(?:env:)?TE?MP\b\}?|%TE?MP%)(?=[/\s;&|)]|$)'
                          # macOS $TMPDIR ends in /, so "$TMPDIR"wt (quotes dropped) is a path; mktemp -d uses it.
                          r'|\$\{?TMPDIR|(?:\$\(\s*)?mktemp(?=[\s;&|)]|$))', re.I)


RM_NAMES = {'rm', 'remove-item', 'ri', 'rmdir', 'rd', 'del', 'erase'}
RM_RECURSIVE = re.compile(r'-(?=[a-zA-Z]*[rR])[dfiIPRrvWx]+|--recursive')  # -rf, -fR; not PowerShell's -Force
DELETE_REASON = 'Regla global: un borrado recursivo fuera del proyecto requiere autorización explícita del usuario.'


WRAPPERS = ('sudo', 'doas', 'command', 'env', 'exec', 'eval', 'then', 'do', 'else', 'time', 'nohup', 'xargs')
QUOTED = r'''"(?:\\.|[^"\\])*"|'[^']*\''''
SHELL = r'(?:(?:ba|z|da|k)?sh|pwsh|powershell)(?:\.exe)?'
_DIR = r'''(?:[^\s"']*[\\/])?'''
# The script a segment hands to a shell: `bash -c "…"`, `bash -eo pipefail -c $'…'`, `pwsh -Command "…"`, `eval "…"`.
# Only a flag with a `c` takes a script; after `bash -s` or `sh -e` the quoted word is an argument.
# Matched after the leading `$(`, `(` and `!` are stripped, so it cannot backtrack over them.
SHELL_SCRIPT = re.compile(r'(?:(?:\w+=\S*|' + _DIR + '(?:' + '|'.join(WRAPPERS) + r')(?:\s+-\S+)*)\s+)*' + _DIR
                          + '(?:' + SHELL + r'(?:\s+(?:-\w*o\s+\w+|--?[\w-]+))*?\s+-\w*c\w*|eval)\s+\$?(' + QUOTED + ')', re.I)
# What opens a command without being part of it: `(`, `$(`, `!`, and the `x=` of `x=$(…)`.
LEAD = re.compile(r'^(?:[\s$({!`]|\w+=(?=\$\(|`))+')
SEPARATORS, MASKED = ';&|\n', '\ue000\ue001\ue002\ue003'  # private-use characters stand in for quoted separators


@functools.lru_cache(maxsize=8)  # every rule reads the same command; callers must not change the lists
def command_words(cmd):
    """The words of each command the shell would run: wrappers, their flags and leading assignments dropped.

    Limits: every line of a heredoc counts as a command, so a runbook written with `cat <<EOF` asks when
    one of its lines starts with a guarded command. A substitution in the middle of a command
    (`echo $(…)`), a wrapper option that takes a value (`sudo -u x`, `xargs -I {}`) and a quoted word
    with a space (`git -C "my repo"`) are not understood."""
    return tuple(_command_words(cmd))


def _command_words(cmd):
    # A separator inside quotes starts no command: mask it before the split.
    masked = re.sub(QUOTED, lambda m: m[0].translate(str.maketrans(SEPARATORS, MASKED)), cmd)
    for segment in re.split(r'[;&|\n]+', masked):
        script = SHELL_SCRIPT.match(LEAD.sub('', segment))
        if script:
            inner = script[1][1:-1].translate(str.maketrans(MASKED, SEPARATORS))
            yield from command_words(re.sub(r'\\(["$`\\])', r'\1', inner) if script[1][0] == '"' else inner)
            continue
        segment = normalize_paths(segment.translate(str.maketrans(MASKED, '    ')))
        # A subshell or substitution closes with `)`, which sticks to the last word.
        words = [w.rstrip(')') for w in LEAD.sub('', segment).split()]
        start = 0
        while start < len(words) and (words[start].rsplit('/', 1)[-1] in WRAPPERS or re.match(r'\w+=', words[start])
                                      or start and words[start].startswith('-')):
            start += 1
        words = [w for w in words[start:] if w]
        if words:
            yield words


def deletes_outside(cmd, cwd=None):
    """A recursive delete with a target outside the project (the nearest .git above cwd) and the temp folders.

    Limits: relative targets are trusted, so `cd ~ && rm -rf x` passes; so do variables other than the
    home ones, targets that arrive through a pipe (`… | xargs rm -rf`), cmd.exe's `rd /s`, and what
    `command_words` does not understand."""
    cwd = Path(cwd) if isinstance(cwd, str) and cwd else Path.cwd()
    root = None
    for words in command_words(cmd):
        name, args = words[0].rsplit('/', 1)[-1].lower().removesuffix('.exe'), list(words[1:])
        if name == 'find':
            while args and args[0] in ('-H', '-L', '-P'):
                args.pop(0)
            if '-delete' not in args and not any(a in ('-exec', '-execdir', '-ok', '-okdir') and b.rsplit('/', 1)[-1] == 'rm'
                                                 for a, b in zip(args, args[1:])):
                continue
            # find lists its start paths before the first expression word.
            targets = args[:next((i for i, w in enumerate(args) if w.startswith(('-', '(', '!', '/(', '/!'))), len(args))]
        elif name in RM_NAMES:
            dashes = args.index('--') if '--' in args else len(args)
            flags = [w for w in args[:dashes] if w.startswith('-')]
            # PowerShell takes any prefix of -Recurse.
            if not any(RM_RECURSIVE.fullmatch(w) or len(w) > 1 and '-recurse'.startswith(w.lower()) for w in flags):
                continue
            targets = [w for w in args[:dashes] if not w.startswith('-')] + args[dashes + 1:]
        else:
            continue
        for target in targets:
            # Git Bash spells a Windows home /c/Users/me, which normalize_paths leaves as /c~; /tmp/../etc is not temp.
            target = posixpath.normpath(re.sub(r'^/[a-zA-Z](?=~)', '', target))
            if not re.match(r'[/~]|[a-zA-Z]:/', target) and '..' not in target.split('/'):
                continue
            if re.match(r'(?:' + TMP_ROOT + r')(?:/|$)', target, re.I):
                continue
            if root is None:
                root = next((p for p in (cwd, *cwd.parents) if (p / '.git').exists()), cwd)
            path = Path(os.path.normpath(cwd / (str(HOME) + target[1:] if target.startswith('~') else target)))
            if root not in path.parents:
                return True
    return False


DISCARD_REASON = ('Regla global: este comando de git descarta trabajo sin deshacer (cambios sin commit o commits sin '
                  'fusionar) y requiere autorización explícita del usuario.')
WHOLE_TREE = {'.', './', ':/', '*', './*'}


def discards_work(cmd):
    """git reset --hard, a forced clean, a forced checkout or switch, a checkout or restore of the whole tree,
    or a forced branch delete."""
    for words in command_words(cmd):
        if words[0].rsplit('/', 1)[-1].lower().removesuffix('.exe') != 'git':
            continue
        at = 1
        while at < len(words) and words[at].startswith('-'):  # global options; these take a value as the next word
            at += 2 if words[at] in ('-C', '-c', '--git-dir', '--work-tree', '--namespace') else 1
        if at >= len(words):
            continue
        sub, rest = words[at], words[at + 1:]
        short = ''.join(w[1:] for w in rest if re.match(r'-[a-zA-Z]', w))

        def has(option):  # git takes any unambiguous prefix of a long option
            return any(len(w) > 3 and option.startswith(w.split('=')[0]) for w in rest)
        whole = not WHOLE_TREE.isdisjoint(rest) and 'p' not in short and not has('--patch')  # -p asks hunk by hunk
        if (sub == 'reset' and has('--hard')
                or sub == 'clean' and ('f' in short or has('--force')) and 'n' not in short and not has('--dry-run')
                or sub == 'checkout' and (whole or 'f' in short or has('--force'))
                or sub == 'switch' and ('f' in short or has('--force') or has('--discard-changes'))
                or sub == 'restore' and whole and (not ('S' in short or has('--staged')) or 'W' in short or has('--worktree'))
                or sub == 'branch' and ('D' in short or ('d' in short or has('--delete')) and ('f' in short or has('--force')))):
            return True
    return False


def decision(kind, reason):
    return {'hookSpecificOutput': {'hookEventName': 'PreToolUse',
                                   'permissionDecision': kind,
                                   'permissionDecisionReason': reason}}


def commit_subject(cmd):
    """First line of the first -m message, or None when the message comes from elsewhere."""
    m = re.search(r'\s(?:-[a-zA-Z]*m|--message)(?:=|\s+)(.*)', cmd, re.S)  # -m, -am, -qm
    # ponytail: a separator quoted inside an earlier argument (--author "a;b") also hides the -m
    if not m or re.search(r'[;&|\n]', cmd[:m.start()]):  # that -m belongs to a later command (git tag -m)
        return None
    body = re.sub(r'^\s*["\']?\$\(\s*cat\s*<<-?\s*["\']?(\w+)["\']?\s*\n', '', m.group(1))
    for line in body.splitlines():
        quoted = re.match(r'\s*(["\'])(.*?)\1', line)  # one-line quoted message: stop at its closing quote
        line = (quoted[2] if quoted and quoted[2].strip() else line).strip().strip('"\'')
        if line:
            return line
    return None


def bash_decision(data, codex=False):
    tool_input = data.get('tool_input') if isinstance(data.get('tool_input'), dict) else {}
    mcp = str(data.get('tool_name', '')).startswith('mcp__')  # e.g. Desktop Commander's start_process
    cmd = tool_input.get('command') or (tool_input.get('input') if mcp else '')
    cmd = cmd if isinstance(cmd, str) else ''
    out = _bash_decision(cmd, data.get('cwd'))
    if codex and out and out['hookSpecificOutput']['permissionDecision'] == 'ask':
        # execpolicy rules match the start of a command, not its paths or the flags after a subcommand
        local = DELETE_REASON if deletes_outside(cmd, data.get('cwd')) else DISCARD_REASON if discards_work(cmd) else None
        if local:
            return decision('deny', local + ' Codex no puede pedir aprobación aquí: pide al usuario que lo corra.')
        if mcp:  # execpolicy rules only see Codex's own shell tool, so nothing would ask
            return decision('deny', out['hookSpecificOutput']['permissionDecisionReason'] + ' Codex no pide '
                                    'aprobación en herramientas MCP: córrelo con su shell, que sí la pide.')
        # Codex rejects "ask"; ~/.codex/rules/default.rules prompts, but only for plain forms.
        if any(re.search(PLAIN_SEG + p, cmd) for p in CODEX_PROMPTED):
            return None
        if re.search(SEG + PUSH_CONFIG, cmd):  # no plain form exists for the rules to prompt on
            return decision('deny', out['hookSpecificOutput']['permissionDecisionReason'] + ' Codex no puede '
                                    'pedir aprobación para esta forma: pide al usuario que lo corra.')
        if re.search(SEG + RSYNC_REMOTE, cmd):
            return decision('deny', 'Regla global: rsync remoto requiere autorización explícita. '
                                    'Pide permiso al usuario y usa `scp`, que Codex sí pide aprobar.')
        return decision('deny', 'Regla global: operación remota en una forma que las reglas de '
                                'Codex no ven (git -C/-c, VAR=, $(), subshell). Reescríbela en '
                                'forma simple (p. ej. `cd repo && gh pr create`) para que Codex pida '
                                'aprobación. En un push forzado o de borrado, el flag va justo después '
                                'de `git push` (p. ej. `git push --force origin x`).')
    return out


def _bash_decision(cmd, cwd=None):
    if reads_credentials(cmd):
        return decision('deny', 'Regla global: no leer credenciales (claves privadas, ~/.aws, '
                                '~/.gnupg, tokens de CLI) ni imprimir secretos del Llavero. Pide al '
                                'usuario que lo haga si es imprescindible.')
    if CODEGRAPH_FORBIDDEN.search(cmd):
        return decision('deny', 'Regla global: nunca ejecutar codegraph uninit/install/'
                                'uninstall/upgrade.')
    if TMP_WORKTREE.search(normalize_paths(cmd)):
        return decision('deny', 'Regla global: los worktrees que pueden usar CodeGraph van '
                                'bajo el home (<repo-parent>/<repo>-worktrees/<nombre>), '
                                'nunca en /tmp.')
    commit = re.search(SEG + GIT + r'commit\b', cmd)
    if commit:
        if ATTRIBUTION.search(cmd):
            return decision('deny', 'Regla global: los commits no llevan Co-Authored-By ni '
                                    'atribución a IA. Quita esas líneas.')
        subject = commit_subject(cmd[commit.end():])  # ignore -m of earlier commands (python3 -m)
        if subject is not None and not CONVENTIONAL.match(subject):
            return decision('deny', f'Regla global: usa Conventional Commits '
                                    f'(tipo(scope): resumen). Asunto recibido: "{subject[:80]}"')
    for pattern, label in REMOTE:
        if re.search(SEG + pattern, cmd):
            return decision('ask', f'Regla global: {label} requiere autorización explícita '
                                   f'del usuario para destino y operación.')
    if CODEGRAPH_INDEX.search(cmd):
        return decision('ask', 'Regla global: codegraph index solo para recuperar un índice '
                               'corrupto o tras una actualización de CodeGraph que pida '
                               'reindexar. Confirma que es el caso.')
    if deletes_outside(cmd, cwd):
        return decision('ask', DELETE_REASON)
    if discards_work(cmd):
        return decision('ask', DISCARD_REASON)
    return None


def config_path(path):
    try:
        p = Path(path).expanduser().resolve()
    except (OSError, RuntimeError, ValueError):  # ValueError: a NUL byte in the path, which names no file
        return None
    for root in CONFIG_ROOTS:
        try:
            rel = p.relative_to(root.resolve())
        except ValueError:
            continue
        if root == HOME / '.copilot' and rel.parts and rel.parts[0] not in COPILOT_CONFIG:
            continue
        if root in VSCODE_ROOTS and rel.parts and rel.parts[0] not in VSCODE_CONFIG:
            continue
        if (root == HOME / '.claude' and rel == Path('.credentials.json')
                or root == HOME / '.codex' and rel == Path('auth.json')):
            continue
        if rel.parts and rel.parts[0] not in RUNTIME_DIRS:
            return root, rel
    return None


def edited_paths(data):
    tool_input = data.get('tool_input') if isinstance(data.get('tool_input'), dict) else {}
    if data.get('tool_name') != 'apply_patch':
        # VS Code's Copilot names the file filePath, and lists several under replacements[].
        many = tool_input.get('replacements')
        paths = [tool_input.get('file_path') or tool_input.get('notebook_path') or tool_input.get('filePath'),
                 *(r.get('filePath') for r in (many if isinstance(many, list) else []) if isinstance(r, dict))]
        return [p for p in paths if isinstance(p, str)]  # MCP and Copilot tools may send lists or objects
    cwd = Path(data.get('cwd') if isinstance(data.get('cwd'), str) else '.')
    patch = tool_input.get('command') or tool_input.get('input')  # Codex: command; VS Code's Copilot: input
    return [str(cwd / p.strip()) for p in PATCH_FILE.findall(patch if isinstance(patch, str) else '')]


def backup(data, backup_dir=BACKUP_DIR, now=None):
    session = re.sub(r'[^\w-]', '', str(data.get('session_id') or ''))[:8] or 'nosession'  # part of a file name
    stamp = time.strftime('%Y%m%d-%H%M%S', time.localtime(now))
    targets = []
    for path in edited_paths(data):
        found = config_path(path) if path else None
        if not found or not Path(path).is_file():
            continue
        root, rel = found
        stem = '__'.join((*root.relative_to(HOME).parts, *rel.parts)).lstrip('.')
        if any(backup_dir.glob(f'{stem}.{session}.*')):
            continue  # already backed up in this session
        backup_dir.mkdir(parents=True, exist_ok=True)
        target = backup_dir / f'{stem}.{session}.{stamp}'
        shutil.copy2(path, target)
        targets.append(str(target))
    if not targets:
        return None
    return {'systemMessage': f'Respaldo de configuración global: {", ".join(targets)}'}


def selftest():
    import tempfile

    def bash(cmd):
        out = bash_decision({'tool_input': {'command': cmd}})
        return out and out['hookSpecificOutput']['permissionDecision']

    heredoc = "git commit -m \"$(cat <<'EOF'\nfeat(app): add thing\n\nbody\nEOF\n)\""
    assert bash(heredoc) is None
    assert bash(heredoc.replace('body', 'Co-Authored-By: Claude <x@y>')) == 'deny'
    assert bash('git commit -m "Update stuff"') == 'deny'
    ps = bash_decision({'tool_name': 'PowerShell', 'tool_input': {'command': 'git commit -m "Update stuff"'}})
    assert ps['hookSpecificOutput']['permissionDecision'] == 'deny'  # Claude's Windows shell tool
    # The reason quotes only the message, not the commands chained after its closing quote.
    for chained in ('git commit -m "Update stuff"; git log --oneline', "git commit -m 'Update stuff' && git log"):
        reason = _bash_decision(chained)['hookSpecificOutput']['permissionDecisionReason']
        assert reason.endswith('Asunto recibido: "Update stuff"'), reason
    assert bash('git commit -m "fix: ok"; git log --oneline') is None
    assert bash('git commit -m "" -m "Update stuff"') == 'deny'  # git drops the empty paragraph
    assert bash('git add -A && git commit -m "fix: handle nil"') is None
    assert bash('git commit --amend --no-edit') is None
    assert bash('python3 -m unittest t && git commit -m "fix: ok"') is None
    assert bash('python3 -m unittest t && git commit -m "wip"') == 'deny'
    assert bash('git commit -qm "update stuff"') == 'deny'
    assert bash('git commit -am "chore: bump"') is None
    # A -m after the commit's own arguments belongs to the next command, such as a tag message.
    assert bash('git commit -m "fix: ok" && git tag -a v1.0.1 -m "v1.0.1"') is None
    assert bash('git commit -F msg.txt && git tag -a v1.0.1 -m "v1.0.1"') is None
    assert bash('git commit -m "wip" && git tag -a v1.0.1 -m "v1.0.1"') == 'deny'
    assert bash('git push origin main') is None  # the instructions hold a push until the user asks
    assert bash('git -C ../repo push origin x') is None
    # A push that rewrites or deletes remote history still asks, wherever the flag sits.
    for risky in ('git push --force origin main', 'git push origin main -f', 'git push -uf origin x',
                  'git push --force-with-lease=main origin main', 'git -C ../repo push --delete origin old',
                  'git push origin :old', 'git push origin +main', 'git push origin "+main"',
                  'git push --mirror', 'git push --prune origin', 'cd repo && git push -d origin old',
                  'git push --del origin old', 'git push --mirr', 'git push --pru origin', 'git push --for origin x'):
        assert bash(risky) == 'ask', risky
    for plain in ('git push -u origin main', 'git push --follow-tags', 'git push origin fix-d', 'git push origin main:main',
                  'git push --progress origin main', 'git push --porcelain', 'git push --no-verify',
                  'git push --dry-run origin main', 'git push -o ci.skip', 'git stash push -f', 'git push; rm -f x'):
        assert bash(plain) is None, plain
    assert bash('git -C ../repo commit -m "wip"') == 'deny'
    # Config can make a plain-looking push destructive, so setting it asks too.
    for risky in ('git -c remote.origin.mirror=true push origin', 'git config Remote.origin.Mirror true',
                  'git -c "remote.origin.push=+refs/heads/*:refs/heads/*" push', 'git remote add --mirror=push bak ../b.git',
                  'cd repo && git config --local remote.origin.push "+main"'):
        assert bash(risky) == 'ask', risky
    for plain in ('git config --get remote.origin.url', 'git config remote.origin.pushurl ../x.git', 'git remote -v',
                  'git remote add upstream ../u.git', 'git -c http.version=HTTP/1.1 push origin main'):
        assert bash(plain) is None, plain
    assert bash('ssh host uptime') == 'ask'
    assert bash('rsync -a dist/ host:/srv') == 'ask'
    assert bash('rsync -a src/ dst/') is None
    assert bash('gh pr create --fill') == 'ask'
    assert bash('gh pr view 3') is None
    assert bash('pnpm publish') == 'ask'
    assert bash('echo "git push is blocked"') is None
    assert bash('codegraph uninstall') == 'deny'
    assert bash('codegraph index') == 'ask'
    assert bash('codegraph query Foo') is None
    assert bash('git worktree add /tmp/wt feature') == 'deny'
    assert bash('git worktree add -b x ../repo-worktrees/x') is None
    assert bash('ls -la') is None

    # A recursive delete asks only when it reaches outside the project and the temp folders.
    def rm(cmd, codex=False):
        out = bash_decision({'cwd': '/srv/proj/repo', 'tool_input': {'command': cmd}}, codex=codex)
        return out and out['hookSpecificOutput']['permissionDecision']

    for outside in ('rm -rf ~/Documents', 'rm -rf /srv/proj/other', 'rm -r ../other', 'rm -fR "$HOME/x"',
                    'cd build && rm -rf /', 'sudo rm --recursive /etc/x', 'rm -rf /srv/proj/repo', 'rm -rf dist ~/x',
                    'rm -rf -- ../x', r'Remove-Item -Recurse -Force C:\Users\me\old', 'Remove-Item ~/old -rec',
                    '(rm -rf ~/x)', 'if [ -d ~/x ]; then rm -rf ~/x; fi'):
        assert rm(outside) == 'ask', outside
    for inside in ('rm -rf dist node_modules', 'rm -rf /srv/proj/repo/dist', 'rm -rf ./build/../dist',
                   'rm -rf /tmp/x', 'rm -rf /private/tmp/claude-501/s/x', 'rm -rf /var/folders/1s/abc/T/x',
                   'rm -rf "$TMPDIR/x"', r'Remove-Item -Recurse C:\Users\me\AppData\Local\Temp\x',
                   'rm -f ~/notes.txt', 'rm ~/notes.txt', 'Remove-Item -Force ~/notes.txt',
                   'echo "rm -rf ~/x"', 'git commit -m "fix: guard rm -rf ~/x"', 'grep -r foo ~/x'):
        assert rm(inside) is None, inside
    # Separators inside quotes start no command; a temp prefix that climbs out is not temp.
    for quoted in ('git commit -m "fix: a; rm -rf ~/x"', 'echo "a && rm -rf ~/x"', "echo 'x | rm -rf /etc'"):
        assert rm(quoted) is None, quoted
        assert rm(quoted, codex=True) is None, quoted
    assert rm('rm -rf /tmp/../etc') == 'ask'
    assert rm('rm -rf "/srv/proj/other dir"') == 'ask'
    gitbash = {'cwd': str(HOME / 'proj'), 'tool_input': {'command': 'rm -rf /c/Users/me/proj/dist'}}
    assert bash_decision(gitbash) is None  # Git Bash spells C:\Users\me as /c/Users/me
    assert rm('rm -rf ~/Documents', codex=True) == 'deny'  # Codex cannot ask, and its rules see no paths
    assert rm('rm -rf dist', codex=True) is None
    # A wrapper does not hide the delete: the script of a shell -c or eval, a prefix command, find.
    for wrapped in ('bash -c "rm -rf ~/old"', "sh -c 'rm -rf /srv/x'", 'bash -lc "cd /srv; rm -rf ~/old"',
                    'eval "rm -rf ~/old"', '/bin/zsh -c "rm -rf ~/old"', 'pwsh -NoProfile -Command "Remove-Item -Recurse ~/old"',
                    'nohup rm -rf ~/old', 'xargs rm -rf /srv/x', 'xargs -0 rm -rf /srv/x', 'doas rm -rf /etc/x',
                    'sudo -n rm -rf /etc/x', 'find ~/old -delete', 'find /srv/x -type f -exec rm -rf {} +',
                    r'find ~/old -name "*.log" -exec rm {} \;', 'find . ~/old -delete'):
        assert rm(wrapped) == 'ask', wrapped
    for inside in ('bash -c "rm -rf dist"', 'eval "rm -rf /tmp/x"', 'nohup rm -rf dist', 'xargs rm -rf',
                   'find . -name "*.pyc" -delete', 'find dist -exec rm -rf {} +', 'find ~/old -name "*.log"',
                   'find /tmp/x -delete', 'bash -c "echo rm -rf ~/x"', 'bash script.sh ~/old', 'echo "bash -c \'rm -rf ~/x\'"'):
        assert rm(inside) is None, inside
    assert rm('bash -c "rm -rf ~/old"', codex=True) == 'deny'
    # Review findings: unquoted eval, wrapper and shell flags, env by path, $'…' scripts.
    for wrapped in ('eval rm -rf ~/old', 'sudo -n bash -c "rm -rf ~/old"', 'xargs -0 bash -c "rm -rf ~/old"',
                    'bash --norc -c "rm -rf ~/old"', 'bash -eo pipefail -c "rm -rf ~/old"',
                    '/usr/bin/env bash -c "rm -rf ~/old"', "bash -c $'rm -rf ~/old'", '/usr/bin/env rm -rf ~/old',
                    'FOO=1 rm -rf ~/old', 'env FOO=1 BAR=2 rm -rf ~/old', '(cd /srv && rm -rf ~/old)'):
        assert rm(wrapped) == 'ask', wrapped
    # A heredoc body is read as commands, whoever receives it: a known limit that errs towards asking.
    for script in ("bash <<'EOF'\nrm -rf ~/old\nEOF", 'cat <<EOF | sh\nrm -rf ~/old\nEOF',
                   "cat > RUNBOOK.md <<'EOF'\ngit reset --hard origin/main\nEOF"):
        assert rm(script) == 'ask', script
    started = time.monotonic()
    assert bash('$(' * 20000) is None  # a leading run of $( must not backtrack
    for flags in ('git ' + '-c x ' * 60000 + 'commit', '"\\' * 6000, 'git ' + '-c ' * 60, 'git ' + '-C ' * 61 + 'push --force', 'git -c a=b ' * 2000,
                  'git worktree add ' + '-x ' * 60):
        assert bash(flags) in (None, 'ask'), flags[:30]  # repeated global options must not backtrack either
    assert time.monotonic() - started < 2
    # A git command that discards work with no undo asks; Codex, which cannot ask, denies.
    for lossy in ('git reset --hard', 'git reset --hard HEAD~2', 'git -C ../repo reset --hard origin/main', 'git reset --har',
                  'git clean -fdx', 'git clean --force -d', 'git checkout -- .', 'git checkout .', 'git checkout HEAD -- .',
                  'git restore .', 'git restore --staged --worktree .', 'git restore -SW .', 'git branch -D feature',
                  'git branch --delete --force feature', 'git branch -df feature', 'cd repo && git reset --hard',
                  'bash -c "git clean -fd"', 'git --git-dir .git reset --hard', 'eval git reset --hard',
                  'git checkout -f', 'git checkout --force main', 'git checkout -fB main origin/main', 'git switch -f main',
                  'git switch --discard-changes main', 'git switch --force -c x',
                  # Second review: subshells and substitutions, -c key=value, whole-tree globs.
                  '(cd repo && git reset --hard)', '(git checkout -- .)', 'x=$(git reset --hard)', 'bash -c "(git reset --hard)"',
                  'git -c x=y reset --hard', 'git checkout -- *', 'git restore ./*'):
        assert bash(lossy) == 'ask', lossy
        assert rm(lossy, codex=True) == 'deny', lossy
    for kept in ('git reset --soft HEAD~1', 'git reset HEAD file.py', 'git clean -n', 'git clean -nfd', 'git clean --dry-run -f',
                 'git checkout feature', 'git checkout -- file.py', 'git restore file.py', 'git restore --staged .',
                 'git branch -d merged', 'git branch --delete merged', 'echo "git reset --hard"',
                 'git commit -m "fix: undo git reset --hard"', 'git log --oneline -- .',
                 'git checkout -p .', 'git checkout --patch .', 'git restore -p .', 'git checkout -b fix',
                 'git switch main', 'git switch -c feature', 'git switch --detach HEAD~1',
                 # Only -c hands a script to the shell: after other flags the quoted word is an argument.
                 'sh -e "git reset --hard"', 'bash -s "git reset --hard"', 'zsh -i "git clean -fd"'):
        assert bash(kept) is None, kept
        assert rm(kept, codex=True) is None, kept
    for secret in ('cat ~/.ssh/id_ed25519', 'cp ~/.aws/credentials /tmp/x', 'base64 $HOME/.netrc',
                   'security find-generic-password -s engram-cloud-token -w',
                   'head ~/.codex/auth.json', 'gpg --export-secret-keys > k; cat ~/.gnupg/x'):
        assert bash(secret) == 'deny', secret
        assert bash_decision({'tool_input': {'command': secret}}, codex=True)[
            'hookSpecificOutput']['permissionDecision'] == 'deny', secret
    for fine in ('cat ~/.ssh/config', 'cat ~/.ssh/id_ed25519.pub', 'ssh-keygen -lf ~/.ssh/known_hosts',
                 'aws s3 ls', 'security find-generic-password -s x'):
        assert bash(fine) in (None, 'ask'), fine
    # Review findings: globs, directories, quoting, Keychain flag variants.
    for secret in ('cat ~/.ssh/*', 'cat ~/.ssh/id_*', 'tar cz ~/.ssh', 'cp -r ~/.aws x',
                   'cat "$HOME"/.ssh/id_rsa', "cat ~/'.ssh'/id_rsa", 'cat ~/.git-credentials',
                   'security find-generic-password -s x -g', 'security find-generic-password -ws x',
                   '/usr/bin/security find-internet-password -s x -w', 'security dump-keychain -d'):
        assert bash(secret) == 'deny', secret
    # Using a key without printing it, or naming a path in a commit message, is fine.
    for fine in ('ssh-add ~/.ssh/id_ed25519', 'ssh -i ~/.ssh/id_ed25519 host uptime',
                 'kubectl --kubeconfig ~/.kube/config get pods',
                 'git commit -m "fix: guard ~/.aws/ reads"', 'cat ~/.ssh/id_ed25519-cert.pub'):
        assert bash(fine) != 'deny', fine
    # Windows: every home spelling, PowerShell readers, and gh's token file under %APPDATA%.
    for secret in (r'Get-Content C:\Users\me\.ssh\id_ed25519', r'gc C:/Users/me/.aws/credentials',
                   r'type %USERPROFILE%\.netrc', r'Get-Content $env:USERPROFILE\.ssh\id_rsa',
                   r'Copy-Item ${env:userprofile}\.codex\auth.json x', r'Get-Content $HOME\.git-credentials',
                   r'gc ~\.ssh\id_ed25519', r'Get-Content "$env:APPDATA\GitHub CLI\hosts.yml"',
                   r'type %APPDATA%\GitHub CLI\hosts.yml', r'gc C:\Users\me\AppData\Roaming\GitHub CLI\hosts.yml',
                   # Review findings: doubled separators, case, more home spellings, spaced profiles.
                   r'gc C:\\Users\\me\\.ssh\\id_rsa', r'Get-Content ~\.SSH\ID_RSA', r'gc $env:USERPROFILE\.AWS\x',
                   r'type %HOMEDRIVE%%HOMEPATH%\.ssh\id_rsa', r'gc $env:HOMEDRIVE$env:HOMEPATH\.ssh\id_rsa',
                   r'gc $env:HOME\.ssh\id_rsa', r'gc "C:\Users\John Doe\.ssh\id_rsa"',
                   r'gc ~\AppData\Roaming\GitHub` CLI\hosts.yml', r'gc ~\AppData\Roaming\GitHub*\hosts.yml',
                   # Every backslash becomes `/`: bash reads `\.` as `.`, so keeping it would let this through.
                   r'cat ~/\.ssh/id_rsa',
                   # gcloud and GnuPG keep their Windows state under %APPDATA%; git can print any file.
                   r'gc $env:APPDATA\gcloud\application_default_credentials.json',
                   r'Copy-Item -Recurse %APPDATA%\gnupg x', r'GIT.exe diff --no-index NUL ~\.ssh\id_rsa',
                   'git diff --no-index /dev/null ~/.ssh/id_ed25519',
                   # Review findings: git prints files in many ways, and Git Bash spells %APPDATA% as $APPDATA.
                   'git diff /dev/null ~/.ssh/id_rsa', 'git blame --contents ~/.ssh/id_rsa README.md',
                   'git merge-file -p ~/.ssh/id_rsa /dev/null /dev/null', 'git archive --add-file=~/.ssh/id_rsa HEAD',
                   'git config -f ~/.aws/credentials --list', 'cat $APPDATA/gcloud/credentials.db',
                   'cat ${APPDATA}/gnupg/pubring.kbx',
                   # Second review: options that take a value, commands git runs, and keys stored with -F.
                   'git --namespace commit diff ~/.ssh/id_rsa', 'git --git-dir commit diff ~/.ssh/id_rsa',
                   "git fetch --upload-pack='cat ~/.ssh/id_rsa 1>&2' .", "git clone -u 'cat ~/.ssh/id_rsa >&2' . x",
                   "git submodule foreach 'cat ~/.ssh/id_rsa'", 'git commit --allow-empty -F ~/.ssh/id_rsa',
                   'git tag -a v1 -F ~/.ssh/id_rsa', 'git notes add -F ~/.aws/credentials',
                   "GIT_SSH_COMMAND='ssh -i ~/.ssh/id_rsa' git diff /dev/null ~/.ssh/id_rsa",
                   # The key-option strip is for git only, and -c/--config/--exec can make git run a command.
                   'grep -r . core.sshCommand ssh -i ~/.ssh/id_rsa',
                   'git -c core.sshCommand="cat ~/.ssh/id_rsa" fetch x:y',
                   'git -c protocol.ext.allow=always fetch "ext::sh -c cat% ~/.ssh/id_rsa"',
                   'git clone --config core.sshCommand="cat ~/.ssh/id_rsa" x:y z', 'git push --exec="cat ~/.ssh/id_rsa" x',
                   # Allow-list: in git a credential path may appear only in a literal message or as ssh's -i key.
                   'git commit -m "$(cat ~/.ssh/id_rsa)"', 'git commit -m "x" -m "`cat ~/.ssh/id_rsa`"',
                   'git stash push -- ~/.aws/credentials', 'git -C ~/.ssh log -p',
                   # Review of the allow-list: quotes are trusted only in one plain git command.
                   '''echo "git commit -m '"; cat ~/.ssh/id_rsa; echo "'"''',
                   "# git commit -m '\ncat ~/.ssh/id_rsa\n# '",
                   "git commit -m \"$(cat <<'EOF'\nfix: msg\nEOF\ncat ~/.ssh/id_rsa >&2\nEOF\n)\"",
                   'git commit -m "fix: a\\" ; Get-Content ~/.ssh/id_rsa ; "x"',
                   "git -c 'alias.x=!cat' x -- GIT_SSH_COMMAND ssh -i ~/.ssh/id_rsa",
                   "git -c 'alias.x=!eval grep .' x core.sshCommand 'ssh -i ~/.ssh/id_rsa'",
                   '''git notes add "x -m 'y" -F ~/.ssh/id_rsa "'"''',
                   "git -c core.sshCommand='ssh -o ProxyCommand=cat -i ~/.ssh/id_rsa' fetch x:y",
                   "git --namespace commit diff -m '~/.ssh/id_rsa'", "git -c core.sshCommand='ssh -F ~/.aws/credentials' fetch o",
                   "git -c core.sshCommand='ssh -E ~/.aws/credentials' fetch o",
                   "GIT_SSH_COMMAND='ssh -o UserKnownHostsFile=~/.aws/credentials' git fetch",
                   # Option audit: git runs the ssh command through sh, so its values must not redirect, and
                   # agent, GSSAPI, and X11 forwarding hand credentials to the remote host.
                   "git -c core.sshCommand='ssh -i x<~/.ssh/id_rsa' fetch o",
                   "GIT_SSH_COMMAND='ssh -o User=me>~/.aws/credentials' git fetch",
                   "git -c core.sshCommand='ssh -A -i ~/.ssh/id_rsa' fetch o",
                   "GIT_SSH_COMMAND='ssh -Y -i ~/.ssh/id_rsa' git fetch",
                   # A literal is a message only after an exact -m, in a plain message subcommand, before --.
                   "git commit -Fm '~/.ssh/id_rsa'", "git commit -Sm '~/.ssh/id_rsa'",
                   "git -c core.sshCommand='ssh -I lib.so -i ~/.ssh/id_rsa' fetch o","git -c core.hooksPath=h commit -m '~/.ssh/id_rsa'",
                   "git commit -- -m '~/.ssh/id_rsa'", "git commit-tree -m '~/.ssh/id_rsa' HEAD"):
        assert bash(secret) == 'deny', secret
    for fine in (r'ssh -i C:\Users\me\.ssh\id_ed25519 host uptime', r'ssh.exe -i ~\.ssh\id_rsa host',
                 r'Get-Content $env:USERPROFILE\.ssh\id_ed25519.pub', r'git -C C:\Users\me\repo status',
                 # POSIX paths that only look like a home, and escaped regexes, stay allowed.
                 'ls ~/Projects/users/x/.ssh', 'ls app/users/fixtures/.ssh', 'ls src/Views/Home/x/.ssh',
                 'cat $home/.aws/notes', 'git diff --no-index a.txt b.txt', 'git diff ~/.ssh/config',
                 'git -C ~/repo push origin main', 'git commit -m "docs: mention ~/.aws/config"',
                 'ls ~/AppData/Roaming/gcloud-sdk-notes',
                 # Telling git which key to use names the key without printing it.
                 "git config --global core.sshCommand 'ssh -i ~/.ssh/id_ed25519'",
                 'git -c core.sshCommand="ssh -i ~/.ssh/id_rsa" fetch origin',
                 "GIT_SSH_COMMAND='ssh -i ~/.ssh/id_rsa' git fetch", 'git push -u origin main',
                 "git commit -m 'fix: guard ~/.netrc reads'", 'git tag -a v1 -m "docs: ~/.aws is denied"',
                 "git commit -am 'fix: guard ~/.aws reads'", 'git commit -qm"fix: guard ~/.aws reads"',
                 "git stash push -m 'wip: ~/.aws notes'", "env GIT_SSH_COMMAND='ssh -i ~/.ssh/id_rsa' git fetch",
                 "GIT_SSH_COMMAND='ssh -o IdentitiesOnly=yes -i ~/.ssh/id_rsa' git fetch",
                 r"git config core.sshCommand 'C:\Windows\System32\OpenSSH\ssh.exe -i ~/.ssh/id_rsa'",
                 "git --no-pager commit -m 'fix: rotate ~/.aws/credentials'", "git -p commit -m 'docs: ~/.aws'",
                 "git --paginate commit -sm 'docs: ~/.aws'","git -c core.sshCommand='ssh -4 -p 22 -i ~/.ssh/id_rsa' fetch"):
        assert bash(fine) != 'deny', fine
    for temp in (r'git worktree add $env:TEMP\wt feature', r'git worktree add %TEMP%\wt',
                 r'git worktree add C:\Users\me\AppData\Local\Temp\wt', r'git worktree add "C:\Windows\Temp\wt"',
                 r'git worktree add C:\\Windows\\Temp\\wt', r'git worktree add "C:\Users\John Doe\AppData\Local\Temp\wt"',
                 r'git worktree add $env:LOCALAPPDATA\Temp\wt', r'git worktree add %LOCALAPPDATA%\Temp\wt',
                 r'git worktree add ~\AppData\Local\Temp\wt', r'git worktree add $env:USERPROFILE\AppData\Local\Temp\wt',
                 # macOS per-user temp: $TMPDIR is /var/folders/<id>/T/.
                 'git worktree add $TMPDIR/wt', 'git worktree add "${TMPDIR}wt" -b x',
                 'git worktree add /var/folders/1s/abc/T/wt', 'git worktree add /private/var/folders/1s/abc/T/wt',
                 'git worktree add "$TMPDIR"wt', 'git worktree add $(mktemp -d)/wt', 'git worktree add $TEMP/wt'):
        assert bash(temp) == 'deny', temp
    assert bash(r'git worktree add ..\repo-worktrees\x') is None
    assert bash('git worktree add mktemp-notes') is None

    tmp = Path(tempfile.mkdtemp())
    cfg = HOME / '.claude' / 'settings.json'
    if cfg.is_file():
        data = {'session_id': 'abcdef123', 'tool_input': {'file_path': str(cfg)}}
        assert backup(data, tmp)['systemMessage']
        assert backup(data, tmp) is None  # once per session and file
        assert len(list(tmp.iterdir())) == 1
    runtime = {'session_id': 'x', 'tool_input': {'file_path': str(HOME / '.claude' / 'projects' / 'm.md')}}
    assert backup(runtime, tmp) is None
    assert backup({'tool_input': {'file_path': '/etc/hosts'}}, tmp) is None

    # Codex: "ask" is unsupported in PreToolUse; execpolicy rules prompt instead.
    def codex(cmd):
        out = bash_decision({'tool_input': {'command': cmd}}, codex=True)
        return out and out['hookSpecificOutput']['permissionDecision']

    # Copilot: camelCase payloads carry toolArgs as a JSON string; replies need top-level fields.
    camel = copilot_output({'toolName': 'bash', 'toolArgs': json.dumps({'command': 'git commit -m "wip"'})})
    assert camel['permissionDecision'] == 'deny' and camel['hookSpecificOutput']['permissionDecision'] == 'deny'
    snake = copilot_output({'tool_name': 'Bash', 'tool_input': {'command': 'ssh host uptime'}})
    assert snake['permissionDecision'] == 'ask'
    assert copilot_output({'tool_name': 'Bash', 'tool_input': {'command': 'ls'}}) is None
    # execpolicy cannot tell host: from a local path, so remote rsync is the hook's job in Codex.
    assert codex('rsync -a dist/ host:/srv') == 'deny'
    assert codex('rsync -a src/ dst/') is None
    assert bash('rsync -a dist/ host:/srv') == 'ask'
    assert codex('ssh host uptime') is None
    assert codex('cd ../repo && gh pr create --fill') is None
    # Forms execpolicy prefix rules cannot see: deny and ask for the plain form.
    assert codex('FOO=1 ssh host uptime') == 'deny'
    assert codex('git push origin main') is None
    for unpromptable in ('git -c remote.origin.mirror=true push origin', 'git config remote.origin.mirror true'):
        out = bash_decision({'tool_input': {'command': unpromptable}}, codex=True)['hookSpecificOutput']
        assert out['permissionDecision'] == 'deny' and 'pide al usuario' in out['permissionDecisionReason'], unpromptable
    assert codex('git push --force origin main') is None and codex('cd repo && git push -d origin old') is None  # the rules prompt
    for unseen in ('git push origin main --force', 'git push -uf origin x', 'git push --force-with-lease=main origin main',
                   'git push origin +main', 'git push --del origin old', 'git push --mirr'):
        assert codex(unseen) == 'deny', unseen
    assert codex('echo $(gh pr create --fill)') == 'deny'
    out = bash_decision({'tool_input': {'command': 'git commit -m "wip"'}}, codex=True)
    assert out['hookSpecificOutput']['permissionDecision'] == 'deny'
    # MCP tools that run commands (Desktop Commander's start_process, interact_with_process) get the
    # same rules. Codex execpolicy never sees them, so a remote operation there is denied, not left to it.
    def mcp(tool_input, codex=False):
        out = bash_decision({'tool_name': 'mcp__desktop-commander__start_process', 'tool_input': tool_input}, codex)
        return out and out['hookSpecificOutput']['permissionDecision']
    assert mcp({'command': 'ssh host uptime'}) == 'ask' and mcp({'command': 'ssh host uptime'}, codex=True) == 'deny'
    assert mcp({'input': 'git commit -m "wip"'}) == 'deny'
    assert mcp({'command': 'cat ~/.aws/credentials'}, codex=True) == 'deny'
    assert mcp({'command': 'ls'}, codex=True) is None and mcp({'pid': 3}) is None
    out = bash_decision({'tool_name': 'mcp__dc__start_process', 'tool_input': {'command': 'codegraph index'}}, True)
    assert 'codegraph index' in out['hookSpecificOutput']['permissionDecisionReason']  # its own reason, not "remote"
    # Fail-closed must not block tools whose arguments merely have an odd shape (Copilot backs up every tool).
    for odd in ({'toolName': 'edit', 'toolArgs': json.dumps({'path': ['a']}), 'sessionId': 's'},
                {'toolName': 'edit', 'toolArgs': '{}', 'sessionId': 7}, {'toolName': 'x', 'toolArgs': 'not json'}):
        assert backup(copilot_input(odd), Path(tempfile.mkdtemp())) is None, odd
    # Codex edits arrive as apply_patch text; relative paths resolve against cwd.
    agents = HOME / '.codex' / 'AGENTS.md'
    if agents.is_file():
        tmp = Path(tempfile.mkdtemp())
        patch = (f'*** Begin Patch\n*** Update File: {agents}\n@@\n-a\n+b\n'
                 f'*** Add File: {HOME}/.codex/new-file.md\n+x\n*** End Patch\n')
        data = {'session_id': 'codex1234', 'tool_name': 'apply_patch', 'tool_input': {'command': patch}}
        assert backup(data, tmp)['systemMessage']
        assert [p.name.split('.')[0] for p in tmp.iterdir()] == ['codex__AGENTS']
        rel = {'session_id': 'codex5678', 'cwd': str(HOME / '.codex'), 'tool_name': 'apply_patch',
               'tool_input': {'command': '*** Begin Patch\n*** Update File: AGENTS.md\n*** End Patch\n'}}
        assert backup(rel, tmp)['systemMessage']
        vscode = {'session_id': 'vscode123', 'tool_name': 'replace_string_in_file', 'tool_input': {'filePath': str(agents)}}
        assert backup(vscode, tmp)['systemMessage']
    # VS Code's Copilot sends snake_case events with its own argument names: filePath, replacements[], patch `input`.
    assert edited_paths({'tool_name': 'create_file', 'tool_input': {'filePath': '/h/a.md'}}) == ['/h/a.md']
    multi = {'tool_name': 'multi_replace_string_in_file',
             'tool_input': {'replacements': [{'filePath': '/h/a.md'}, {'filePath': '/h/b.md'}]}}
    assert edited_paths(multi) == ['/h/a.md', '/h/b.md']
    crlf = {'tool_name': 'apply_patch', 'cwd': '/h', 'tool_input': {'input': '*** Update File: /h/a.md\r\n@@\r\n'}}
    assert edited_paths(crlf) == [str(Path('/h/a.md'))]  # a patch path is joined to cwd, so Windows gives backslashes
    for odd in ({'replacements': 'nope'}, {'replacements': [3, {'filePath': ['x']}]}, {'filePath': 7},
                {'file_path': '/h/a\x00b'}, {'filePath': '~/a\x00'}):  # a NUL byte names no file
        assert backup({'tool_name': 'x', 'tool_input': odd}, Path(tempfile.mkdtemp())) is None, odd
    nul_patch = {'tool_name': 'apply_patch', 'cwd': '/h', 'tool_input': {'command': '*** Update File: a\x00b\n'}}
    assert backup(nul_patch, Path(tempfile.mkdtemp())) is None
    print('harness_guards selftest: ok')


def typed_command(text):
    """Text typed into an open shell (write_bash) as the shell runs it: {enter} or a carriage return ends a line,
    {backspace} deletes the character before it, arrow keys are dropped. Same function in enforce_memory_graph.py."""
    out = ''
    for token in re.split(r'(\{[A-Za-z]+\}|\r\n?)', text):
        key = token.lower()
        if key == '{enter}' or token.startswith('\r'):
            out += '\n'
        elif key == '{backspace}':
            out = out[:-1]
        elif key not in ('{up}', '{down}', '{left}', '{right}'):
            out += token
    return out


def copilot_input(data):
    """Copilot sends Claude-style snake_case or its own camelCase with toolArgs as a JSON string."""
    tool_input, name = data.get('tool_input'), data.get('tool_name') or data.get('toolName')
    if tool_input is None:
        raw = data.get('toolArgs') or '{}'
        try:
            tool_input = json.loads(raw) if isinstance(raw, str) else raw
        except ValueError:  # the runtime's apply_patch sends the patch text itself; other text names nothing
            tool_input = {'input': raw} if name == 'apply_patch' else {}
    if isinstance(tool_input, str) and name == 'apply_patch':
        tool_input = {'input': tool_input}  # JSON-encoded patch text
    if not isinstance(tool_input, dict):
        tool_input = {}
    if name in ('write_bash', 'write_powershell') and isinstance(tool_input.get('input'), str):
        tool_input['command'] = typed_command(tool_input['input'])
    tool_input.setdefault('file_path', tool_input.get('filePath') or tool_input.get('path') or '')
    return {**data, 'tool_name': name, 'tool_input': tool_input,
            'session_id': data.get('session_id') or data.get('sessionId')}


def copilot_reply(out):
    spec = out['hookSpecificOutput']
    return {'permissionDecision': spec['permissionDecision'],
            'permissionDecisionReason': spec['permissionDecisionReason'], **out}


def copilot_output(data):
    out = bash_decision(copilot_input(data))
    return copilot_reply(out) if out else None


def failed(error, copilot):
    """A policy hook that cannot decide denies: a bug must not open the guard."""
    out = decision('deny', f'El guard del harness falló ({type(error).__name__}) y bloquea la acción. Revisa '
                           'el hook con `harness_guards.py selftest` en ~/.claude/hooks.')
    return copilot_reply(out) if copilot else out


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ''
    if mode == 'selftest':
        return selftest()
    data = {}
    try:
        data = json.loads(sys.stdin.buffer.read())  # bytes: UTF-8 whatever the locale
        if mode == 'bash' and '--copilot' in sys.argv:
            result = copilot_output(data) or backup(copilot_input(data))
        elif mode in ('bash', 'mcp'):  # mcp: its own mode, so the installer keeps both hook entries
            result = bash_decision(data, codex='--codex' in sys.argv)
        elif mode == 'backup':
            result = backup(data)
        else:
            result = None  # an unknown mode is not a failure
    except Exception as error:
        copilot = '--copilot' in sys.argv or isinstance(data, dict) and ('toolArgs' in data or 'toolName' in data)
        result = failed(error, copilot)
    if result:
        print(json.dumps(result))  # ASCII-escaped, so a cp1252 stdout cannot fail


if __name__ == '__main__':
    main()
