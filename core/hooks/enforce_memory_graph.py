"""Stop hook for Claude Code, Codex and Copilot: the evidence gate.

  evidence blocks once when a turn edited code and ran no command that can fail, or subagent, afterwards,
           or edited a risk path and closed without naming the risk.

Reads Claude Code transcripts, Codex rollouts (.jsonl or .jsonl.zst) and Copilot events.
Run with `selftest` to check the transcript logic. Fails open: an error lets the turn stop."""
import json
import re
import sys
from pathlib import Path

EDIT_TOOLS = {'Edit', 'Write', 'MultiEdit', 'NotebookEdit'}
COPILOT_EDITS = {'apply_patch', 'create_file', 'replace_string_in_file', 'multi_replace_string_in_file',
                 'create', 'edit', 'str_replace_editor'}  # VS Code Local names, then the Copilot harness ones


def entries(path):
    opener = open
    if str(path).endswith('.zst'):  # Codex rollouts
        from compression import zstd  # Python 3.14+
        opener = zstd.open
    try:
        with opener(path, 'rt', encoding='utf-8') as f:
            for line in f:
                try:
                    yield json.loads(line)
                except ValueError:
                    continue
    except Exception:  # missing file, or a zstd frame still being written
        return


def codex_item(entry):
    payload = entry.get('payload')
    if entry.get('type') == 'event_msg' and isinstance(payload, dict) \
            and payload.get('type') == 'item_completed':
        return payload.get('item') or {}
    return None


def codex_tool_uses(item):
    kind = item.get('type')
    if kind == 'CommandExecution':
        cmd = item.get('command') or ['']
        return [{'name': 'Bash', 'input': {'command': cmd[-1] if isinstance(cmd, list) else cmd}}]
    if kind == 'McpToolCall':
        return [{'name': f'mcp__{item.get("server")}__{item.get("tool")}', 'input': {}}]
    if kind in ('SubAgentActivity', 'CollabAgentToolCall'):
        return [{'name': 'Subagent', 'input': {}}]
    if kind == 'FileChange':
        return [{'name': 'Edit', 'input': {'changes': item.get('changes') or {}}}]
    return []


def typed_command(text):
    """Text typed into an open shell (write_bash) as the shell runs it: {enter} or a carriage return ends a line,
    {backspace} deletes the character before it, arrow keys are dropped. Same function in harness_guards.py."""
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


def copilot_tool_uses(data):
    name, args = data.get('toolName'), data.get('arguments') or {}
    if not isinstance(args, dict):  # the Copilot harness's apply_patch sends the patch text itself
        args = {'input': args} if name == 'apply_patch' and isinstance(args, str) else {}
    # VS Code's Local harness names first, then the Copilot harness runtime names.
    if name in ('run_in_terminal', 'bash', 'powershell'):
        return [{'name': 'Bash', 'input': {'command': args.get('command') or ''}}]
    if name in ('write_bash', 'write_powershell'):  # text typed into an open shell
        return [{'name': 'Bash', 'input': {'command': typed_command(args['input']) if isinstance(args.get('input'), str) else ''}}]
    if name in ('runSubagent', 'execution_subagent', 'task'):
        return [{'name': 'Subagent', 'input': {}}]  # runs inside the turn: nothing arrives later, unlike Claude's Agent
    if name not in COPILOT_EDITS:
        return [{'name': name or '', 'input': args}]
    # An edit whose path cannot be read still counts as code ('?'): one extra ask beats a missed edit.
    paths = [args.get('filePath'), args.get('path'), *(r.get('filePath') for r in args.get('replacements') or []),
             *re.findall(r'^\*\*\* (?:Add|Update|Delete) File: (.+?)\r?$', str(args.get('input') or ''), re.M)]
    return [{'name': 'Edit', 'input': {'changes': {p: {} for p in paths if p} or {'?': {}}}}]


def tool_uses(entry):
    item = codex_item(entry)
    if item is not None:
        return codex_tool_uses(item)
    if entry.get('type') == 'tool.execution_start':
        return copilot_tool_uses(entry.get('data') or {})
    content = entry.get('message', {}).get('content')
    if entry.get('type') != 'assistant' or not isinstance(content, list):
        return []
    return [c for c in content if c.get('type') == 'tool_use']


def is_user_prompt(entry):
    if entry.get('type') == 'user.message':
        return True  # Copilot
    payload = entry.get('payload')
    if entry.get('type') == 'response_item' and isinstance(payload, dict) \
            and payload.get('type') == 'message' and payload.get('role') == 'user':
        return True  # Codex persists user messages separately from item_completed events
    item = codex_item(entry)
    if item is not None:
        return item.get('type') == 'UserMessage'
    # Tool results arrive as user entries with list content; real prompts are strings.
    return entry.get('type') == 'user' and isinstance(entry.get('message', {}).get('content'), str)


def last_turn_tools(path):
    turn = []
    for e in entries(path):
        if is_user_prompt(e):
            turn = []
        turn.extend(tool_uses(e))
    return turn


SHELLS = ('Bash', 'PowerShell')  # Claude Code on Windows has a separate PowerShell tool


DOC_SUFFIXES = ('.md', '.mdx', '.txt', '.rst')


def code_paths(tool):
    given = tool.get('input', {})
    if 'changes' in given:  # Codex: path -> {type, ...}
        paths = list(given['changes'])
    else:
        paths = [given.get('file_path') or given.get('notebook_path') or '']
    return [p for p in paths if not p.lower().endswith(DOC_SUFFIXES) and '.slices' not in Path(p).parts]


# Commands that pass whether or not the change works, so they are no evidence.
# ponytail: a list of names, not a classifier; a repo whose real check is on it answers with the one-line reason.
READ_ONLY = re.compile(r'(?i)(?:ls|ll|dir|cat|type|head|tail|less|more|wc|pwd|cd|echo|printf|stat|file|which|tree|date|true'
                       r'|grep|egrep|rg|ag|find|fd|codegraph|get-content|gc|get-childitem|gci|get-location|select-string'
                       r'|findstr|git\s+(?:-[Cc]\s+\S+\s+|-(?![Cc]\s)\S+\s+)*(?:status|diff|log|show|branch|rev-parse|ls-files|blame'
                       r'|remote|grep))(?=\s|$)')


def can_fail(tool):
    if tool.get('name') not in SHELLS:
        return tool.get('name') in ('Agent', 'Subagent')
    cmd = str(tool.get('input', {}).get('command') or '')
    # A command that cannot be read still counts: one missed ask beats a block the agent cannot answer.
    return not cmd.strip() or any(seg.strip() and not READ_ONLY.match(seg.strip()) for seg in re.split(r'[;&|\n]+', cmd))


def evidence_decision(data):
    if data.get('stop_hook_active'):
        return None
    turn = last_turn_tools(data.get('transcript_path', ''))
    files, last = set(), -1
    for i, t in enumerate(turn):
        if t.get('name') in EDIT_TOOLS:
            if code_paths(t):
                files.update(code_paths(t))
                last = i
    if not files:
        return None
    reasons = []
    if not any(can_fail(t) for t in turn[last + 1:]):
        n = len(files)
        reasons.append(
            f'Evidencia: este turno editó {n} archivo{"s" if n > 1 else ""} de código y no ejecutó ningún comando '
            'que pueda fallar después de la última edición. Corre la verificación enfocada (test, build o el comando que '
            'muestre que funciona) o di en una línea por qué no aplica.')
    reasons.extend(filter(None, [risk_reason(files, data)]))
    return {'decision': 'block', 'reason': '\n'.join(reasons) + ' No repitas la respuesta anterior.'} if reasons else None


# Paths that make a change Critical whatever the agent judged. Each label is a risk item Slice Flow names.
# ponytail: names only, so auth code in src/app.py goes unseen; add content signals if `harness stats` shows misses.
RISK_PATHS = [
    ('secrets', r'(?:^|/)\.env(?:\.|$)|(?:^|/)(?:secrets?|credentials?)(?:[/._-]|$)|\.(?:pem|key|p12|pfx)$'),
    ('authentication', r'(?:^|/)(?:auth(?:entication|orization|[nz])?|login|sessions?|oauth2?|sso)[/._-]'),
    ('payments', r'(?:^|/)(?:billing|payments?|stripe)[/._-]'),
    ('migrations', r'(?:^|/)(?:migrations?|migrate|alembic/versions)/'),
    ('deploy or environment config', r'(?:^|/)(?:\.github/workflows|\.circleci|terraform|k8s|helm)/|\.tf$'
                                     r'|(?:^|/)(?:\.gitlab-ci\.yml|azure-pipelines[^/]*|Jenkinsfile|Dockerfile[^/]*|docker-compose[^/]*)$'),
]
RISK_LINE = re.compile(r'^[ \t>*_`-]*Risk:[ \t*_`]*(.*)$', re.M | re.I)


def copilot_final_message(path):
    """The last Copilot message of the turn when it is a final answer: text and no tool requests."""
    last = {}
    for e in entries(path):
        if is_user_prompt(e):
            last = {}
        elif e.get('type') == 'assistant.message':
            last = e.get('data') if isinstance(e.get('data'), dict) else {}
    text = last.get('content')
    return text if isinstance(text, str) and text.strip() and not last.get('toolRequests') else None


def risk_reason(files, data):
    message = data.get('last_assistant_message')  # Claude Code and Codex send it
    if not isinstance(message, str):  # VS Code's Copilot does not: its transcript has it, unless it lags
        message = copilot_final_message(data.get('transcript_path', ''))
    if message is None:
        return None
    cwd = data.get('cwd')
    cwd = Path(cwd if isinstance(cwd, str) and cwd else '.')

    def below_root(path):  # a checkout named payments-api must not flag every file in it
        path = cwd / path.replace('\\', '/')  # an absolute path stays as it is
        root = next((d for d in path.parents if (d / '.git').exists()), cwd)
        return path.as_posix().removeprefix(root.as_posix().rstrip('/') + '/')
    paths = [below_root(f) for f in files]
    labels = [label for label, pattern in RISK_PATHS if any(re.search(pattern, p, re.I) for p in paths)]
    lines = RISK_LINE.findall(message)
    if not labels or lines and lines[-1].strip() and not re.match(r'none\b', lines[-1], re.I):
        return None
    return (f'Riesgo: este turno editó rutas de {", ".join(labels)} y la respuesta '
            + ('cierra con `Risk: none`' if lines else 'no trae la línea `Risk:`')
            + '. Por la ruta el cambio es Critical: nombra el ítem (`Risk: <ítem> (razón)`) y aplica esa verificación, '
              'o di en una línea por qué la ruta no es de riesgo.')


def copilot_payload(data):
    """A camelCase Copilot event with the snake_case transcript path the gate reads."""
    return {**data, 'transcript_path': data['transcriptPath']} if 'transcriptPath' in data else data


def selftest():
    import tempfile
    import time

    def transcript(*items):
        # Real transcripts are raw UTF-8 (accents, arrows), not ASCII-escaped JSON.
        f = tempfile.NamedTemporaryFile('w', suffix='.jsonl', delete=False, encoding='utf-8')
        for kind, payload in items:
            if kind == 'prompt':
                f.write(json.dumps({'type': 'user', 'message': {'content': payload}}, ensure_ascii=False) + '\n')
            else:
                f.write(json.dumps({'type': 'assistant', 'message': {'content': [
                    {'type': 'tool_use', 'name': kind, 'input': payload}]}}, ensure_ascii=False) + '\n')
        f.close()
        return f.name


    # Codex rollouts: event_msg/item_completed items, optionally zstd-compressed (Python 3.14+).
    try:
        from compression import zstd as _zstd  # noqa: F401
        has_zstd = True
    except ImportError:
        has_zstd = False

    def codex_transcript(*items, zst=False):
        zst = zst and has_zstd
        f = tempfile.NamedTemporaryFile('wb', suffix='.jsonl.zst' if zst else '.jsonl', delete=False)
        f.close()
        lines = ''.join(json.dumps({'type': 'event_msg', 'payload': {
            'type': 'item_completed', 'item': item}}) + '\n' for item in items)
        if zst:
            from compression import zstd
            with zstd.open(f.name, 'wt', encoding='utf-8') as out:
                out.write(lines)
        else:
            Path(f.name).write_text(lines, encoding='utf-8')
        return f.name

    prompt = {'type': 'UserMessage'}
    src = ('Edit', {'file_path': 'src/a.py'})
    no_check = evidence_decision({'transcript_path': transcript(('prompt', 'x'), src)})
    assert no_check['decision'] == 'block' and 'editó 1 archivo' in no_check['reason']
    test_cmd = ('Bash', {'command': 'pytest'})
    assert evidence_decision({'transcript_path': transcript(('prompt', 'x'), src, test_cmd)}) is None
    assert evidence_decision({'transcript_path': transcript(('prompt', 'x'), test_cmd, src)})['decision'] == 'block'
    assert evidence_decision({'transcript_path': transcript(('prompt', 'x'), src, ('Agent', {}))}) is None
    notes = [('Edit', {'file_path': 'README.md'}), ('Write', {'file_path': '/r/.slices/x.md'})]
    assert evidence_decision({'transcript_path': transcript(('prompt', 'x'), *notes)}) is None
    assert evidence_decision({'transcript_path': transcript(('prompt', 'x'), ('Read', {}))}) is None
    assert evidence_decision({'transcript_path': transcript(('prompt', 'x'), src), 'stop_hook_active': True}) is None
    assert evidence_decision({'transcript_path': '/nonexistent'}) is None
    # A command that cannot fail is not evidence: only read-only commands after the edit still blocks.
    for looked in ('ls -la', 'cat src/a.py', 'git status', 'git diff', 'git -C repo log --oneline | head -5',
                   'grep -n foo src/a.py', 'cd src && ls', 'Get-Content src/a.py'):
        path = transcript(('prompt', 'x'), src, ('Bash', {'command': looked}))
        assert evidence_decision({'transcript_path': path})['decision'] == 'block', looked
    for ran in ('pytest', 'cd app && npm test', 'git status && pytest', 'python3 -m unittest tests.test_x',
                'make build', 'git commit -m "fix: x"', './run.sh'):
        path = transcript(('prompt', 'x'), src, ('Bash', {'command': ran}))
        assert evidence_decision({'transcript_path': path}) is None, ran
    # Risk by path: an edit on a risk path cannot close with `Risk: none` or without the line.
    def closing(message, *paths, cwd='/r', ran=True, **extra):
        tools = [('Edit', {'file_path': p}) for p in paths] + ([test_cmd] if ran else [])
        data = {'transcript_path': transcript(('prompt', 'x'), *tools), 'cwd': cwd, **extra}
        return evidence_decision(data if message is None else {**data, 'last_assistant_message': message})

    risky = closing('Listo.\n\nRisk: none', '/r/src/auth/login.py')
    assert risky['decision'] == 'block' and 'authentication' in risky['reason'], risky
    assert closing('Listo.', '/r/src/auth/login.py')['decision'] == 'block'
    assert closing('Listo.\n\n**Risk:** none', '/r/db/migrations/001_users.sql')['decision'] == 'block'
    several = closing('Risk: none', '/r/.github/workflows/ci.yml', '/r/app/billing/invoice.py', '/r/.env.local')['reason']
    assert all(label in several for label in ('deploy or environment config', 'payments', 'secrets')), several
    assert closing('Listo.\n\nRisk: authentication (cambia la cookie de sesión)', '/r/src/auth/login.py') is None
    assert closing('Risk: none (solo renombra)\n\nRisk: migrations (borra una columna)', '/r/db/migrations/2.sql') is None
    assert closing('Risk: none', '/r/src/app.py', '/r/src/author.py', '/r/tests/test_secrets.py') is None
    # The checkout's own name is not a risk path: files are matched below the repository root.
    named = tempfile.mkdtemp(suffix='-payments-api')
    (Path(named) / '.git').mkdir()
    assert closing('Risk: none', f'{named}/src/util.py', cwd=f'{named}/src') is None
    assert closing('Risk: none', f'{named}/src/auth/token.py', cwd=f'{named}/src')['decision'] == 'block'
    # Review findings: more spellings of the same classes, the root of the edited file, an empty Risk line.
    for path in ('src/authentication/service.py', 'src/authorization/policy.py', 'app/oauth2/client.py',
                 'db/migrate/2024_add.rb', 'alembic/versions/abc.py', '.circleci/config.yml', 'azure-pipelines.yml'):
        assert closing('Risk: none', f'/r/{path}')['decision'] == 'block', path
    assert closing('Risk: none', f'{named}/src/util.py') is None  # edited from a session in another folder
    assert closing('Risk: none', '/r/src/auth/login.py', cwd=123)['decision'] == 'block'
    assert closing('Risk: \n\ntodo bien', '/r/src/auth/login.py')['decision'] == 'block'
    started = time.monotonic()
    assert closing('\n' * 50000, '/r/src/auth/login.py')['decision'] == 'block'
    looked = ('Bash', {'command': 'git ' + '-c ' * 60})  # repeated global options must not backtrack
    assert evidence_decision({'transcript_path': transcript(('prompt', 'x'), src, looked)}) is None
    assert time.monotonic() - started < 2
    both = closing('Risk: none', '/r/src/auth/login.py', ran=False)['reason']
    assert 'Evidencia:' in both and 'Riesgo:' in both, both
    assert closing(None, '/r/src/auth/login.py') is None  # an agent whose Stop payload has no final message
    assert closing('Risk: none', '/r/src/auth/login.py', stop_hook_active=True) is None
    cx_src = {'type': 'FileChange', 'changes': {'src/a.py': {'type': 'update', 'unified_diff': '+x\n'}}}
    cx_migration = {'type': 'FileChange', 'changes': {'db/migrations/3.sql': {'type': 'add'}}}
    cx_closed = {'transcript_path': codex_transcript(prompt, cx_migration, {'type': 'CommandExecution', 'command': ['sh', '-c', 'pytest']}),
                 'cwd': '/r', 'last_assistant_message': 'Done.\n\nRisk: none'}
    assert 'migrations' in evidence_decision(cx_closed)['reason']
    assert evidence_decision({'transcript_path': codex_transcript(prompt, cx_src)})['decision'] == 'block'
    cx_run = {'type': 'CommandExecution', 'command': ['/bin/zsh', '-lc', 'pytest']}
    assert evidence_decision({'transcript_path': codex_transcript(prompt, cx_src, cx_run)}) is None
    cx_look = {'type': 'CommandExecution', 'command': ['/bin/zsh', '-lc', 'git status']}
    assert evidence_decision({'transcript_path': codex_transcript(prompt, cx_src, cx_look)})['decision'] == 'block'
    # A Codex subagent after the edit counts as verification.
    for delegated in ('SubAgentActivity', 'CollabAgentToolCall'):
        assert evidence_decision({'transcript_path': codex_transcript(prompt, cx_src, {'type': delegated})}) is None, delegated
    # Copilot (VS Code) transcripts: user.message and tool.execution_start events.
    def copilot_transcript(*items):
        f = tempfile.NamedTemporaryFile('w', suffix='.jsonl', delete=False, encoding='utf-8')
        for name, args in items:
            event = {'type': 'user.message', 'data': {}} if name == 'prompt' else {
                'type': 'tool.execution_start', 'data': {'toolName': name, 'arguments': args}}
            f.write(json.dumps(event) + '\n')
        f.close()
        return f.name

    cp_src = ('replace_string_in_file', {'filePath': 'src/a.py'})
    cp_block = evidence_decision({'transcript_path': copilot_transcript(('prompt', {}), cp_src)})
    assert cp_block['decision'] == 'block' and 'editó 1 archivo' in cp_block['reason']
    cp_run = ('run_in_terminal', {'command': 'pytest'})
    assert evidence_decision({'transcript_path': copilot_transcript(('prompt', {}), cp_src, cp_run)}) is None
    assert evidence_decision({'transcript_path': copilot_transcript(('prompt', {}), cp_run, cp_src)})['decision'] == 'block'
    # Copilot's Stop payload has no final message: the last one of the turn comes from its transcript.
    def cp_closing(*messages, path='src/auth/login.py'):
        f = tempfile.NamedTemporaryFile('w', suffix='.jsonl', delete=False, encoding='utf-8')
        events = [{'type': 'user.message', 'data': {}},
                  {'type': 'tool.execution_start', 'data': {'toolName': 'replace_string_in_file', 'arguments': {'filePath': path}}},
                  {'type': 'tool.execution_start', 'data': {'toolName': 'run_in_terminal', 'arguments': {'command': 'pytest'}}},
                  *({'type': 'assistant.message', 'data': {'content': text, 'toolRequests': tools}} for text, tools in messages)]
        f.write('\n'.join(json.dumps(e) for e in events))
        f.close()
        return evidence_decision({'transcript_path': f.name, 'cwd': '/r'})

    assert 'authentication' in cp_closing(('Reviso.', [{'name': 'read_file'}]), ('Listo.\n\nRisk: none', []))['reason']
    assert cp_closing(('Listo.', []))['decision'] == 'block'
    assert cp_closing(('Listo.\n\nRisk: authentication (cambia la cookie)', [])) is None
    assert cp_closing(('Risk: none', []), path='src/app.py') is None
    # A message that still requests tools is not the final one: the transcript may lag, so the check is skipped.
    assert cp_closing(('Risk: none', []), ('Voy a correr las pruebas.', [{'name': 'run_in_terminal'}])) is None
    assert cp_closing(('', [])) is None and cp_closing() is None
    # An odd event must not cost the evidence block: the hook fails open on any error.
    odd = copilot_transcript(('prompt', {}), cp_src)
    with open(odd, 'a', encoding='utf-8') as f:
        f.write(json.dumps({'type': 'assistant.message', 'data': 'x'}) + '\n')
    assert 'Evidencia' in evidence_decision({'transcript_path': odd})['reason']

    def cp_decision(*items):
        return evidence_decision({'transcript_path': copilot_transcript(('prompt', {}), *items)})

    assert cp_decision(('create_file', {'filePath': 'README.md'}), ('read_file', {'filePath': 'a.py'})) is None
    multi = ('multi_replace_string_in_file', {'replacements': [{'filePath': 'README.md'}, {'filePath': 'src/b.py'}]})
    assert 'editó 1 archivo' in cp_decision(multi)['reason']
    assert cp_decision(('apply_patch', {'input': '*** Begin Patch'}))['decision'] == 'block'
    # Real Copilot patches name their files in the patch text; real turns also delegate to subagents.
    assert cp_decision(('apply_patch', {'input': '*** Begin Patch\n*** Update File: /r/docs/x.md\n@@\n'})) is None
    two = ('apply_patch', {'input': '*** Begin Patch\n*** Add File: /r/a.py\n+x\n*** Update File: /r/b.py\n@@\n'})
    assert 'editó 2 archivos' in cp_decision(two)['reason']
    assert cp_decision(('apply_patch', {'input': '*** Update File: docs/x.md\r\n@@\r\n'})) is None  # CRLF patch
    for delegate in ('runSubagent', 'execution_subagent'):
        assert cp_decision(cp_src, (delegate, {'description': 'run the tests'})) is None, delegate
    old_turn = copilot_transcript(('prompt', {}), cp_src, ('prompt', {}), ('read_file', {'filePath': 'a.py'}))
    assert evidence_decision({'transcript_path': old_turn}) is None
    print('enforce_memory_graph selftest: ok' + ('' if has_zstd else ' (skipped zstd cases: needs Python 3.14+)'))


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ''
    if mode == 'selftest':
        return selftest()
    raw = sys.stdin.buffer.read()  # bytes: UTF-8 whatever the locale
    if mode != 'evidence':
        return  # a mode an older install still calls: nothing to decide
    try:
        data = json.loads(raw)
        copilot = '--copilot' in sys.argv
        result = evidence_decision(copilot_payload(data) if copilot else data)
    except Exception:
        return
    if result and copilot:
        # VS Code's Copilot reads a Stop decision only inside hookSpecificOutput; Copilot CLI documents the top level.
        result = {**result, 'hookSpecificOutput': {'hookEventName': 'Stop', **result}}
    if result:
        print(json.dumps(result))


if __name__ == '__main__':
    main()
