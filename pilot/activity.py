"""Scripted synthetic activity for the ArcLight Signals pilot. Runs in GitHub Actions only.

    python3 pilot/activity.py start    record the pilot start (once) on the pilot-state branch
    python3 pilot/activity.py step     perform every step that has fallen due, oldest first

Hours are counted from the start. ArcLight polls main every 600 seconds; the
API restart of the pilot falls between hours 6 and 7. Every change is short
synthetic text; pull requests are created, updated, closed and merged through
the REST API with the workflow's own token. Nothing runs after hour 25.

Expected on main: 16 commits reach it (1, 3, 2, PR B's 1 and its merge commit, 1 later
replaced by the force push, its replacement, 5, 1) and 15 stay reachable after the force
push; pull requests A (opened, updated, closed), B (opened, merged) and C (opened,
retitled, closed); one tag.
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

REPOSITORY = os.environ['GITHUB_REPOSITORY']
STATE_BRANCH = 'pilot-state'
STATE_FILE = 'state.json'
ACTIVE_HOURS = 25
MAX_STEPS_PER_RUN = 3
# At most five commits in one push: each new commit costs ArcLight one detail request, and the
# pilot's hourly budget is 45 (idle polling uses 30).
SCHEDULE = [
    (1, 'commit'), (2, 'commits3'), (3, 'pr_open_a'), (4, 'pr_update_a'), (5, 'pr_close_a'),
    (6, 'commits2'), (7, 'pr_open_b'), (8, 'pr_merge_b'), (10, 'commit'), (11, 'force_push'),
    (12, 'tag'), (14, 'burst5'), (16, 'pr_open_c'), (18, 'pr_retitle_c'), (20, 'commit'), (22, 'pr_close_c'),
]


def git(*args, capture=False):
    result = subprocess.run(['git', *args], check=True, text=True, capture_output=capture)
    return result.stdout.strip() if capture else None


def api(method, path, fields=None):
    args = ['gh', 'api', '-X', method, f'repos/{REPOSITORY}/{path}']
    for key, value in (fields or {}).items():
        args += ['-f', f'{key}={value}']
    return json.loads(subprocess.run(args, check=True, text=True, capture_output=True).stdout or 'null')


def utc():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def read_state():
    if subprocess.run(['git', 'ls-remote', '--exit-code', 'origin', 'refs/heads/' + STATE_BRANCH],
                      capture_output=True).returncode != 0:
        return None
    git('fetch', '-q', 'origin', STATE_BRANCH)
    return json.loads(git('show', 'FETCH_HEAD:' + STATE_FILE, capture=True))


def write_state(state):
    """The state lives alone on its own branch, outside main and the monitored refs: one
    parentless commit holding state.json, replaced on every write."""
    blob = subprocess.run(['git', 'hash-object', '-w', '--stdin'], input=json.dumps(state, indent=1) + '\n',
                          text=True, capture_output=True, check=True).stdout.strip()
    tree = subprocess.run(['git', 'mktree'], input=f'100644 blob {blob}\t{STATE_FILE}\n', text=True,
                          capture_output=True, check=True).stdout.strip()
    commit = git('commit-tree', tree, '-m', 'pilot state ' + utc(), capture=True)
    git('push', '-q', '--force', 'origin', commit + ':refs/heads/' + STATE_BRANCH)


def change(note, path='src/auth/session.txt'):
    with open(path, 'a') as out:
        out.write(f'{utc()} {note}\n')
    git('add', path)
    git('commit', '-q', '-m', 'pilot: ' + note)


def on_main():
    git('fetch', '-q', 'origin', 'main')
    git('checkout', '-q', '-B', 'main', 'origin/main')


def open_pull(state, key, title):
    """A branch from main whose commits touch only its own file, so merging it never conflicts."""
    on_main()
    git('checkout', '-q', '-B', 'pilot/' + key)
    os.makedirs('notes', exist_ok=True)
    change(f'pull request {key}: first change', f'notes/pull-{key}.txt')
    git('push', '-q', '--force', 'origin', 'pilot/' + key)
    pull = api('POST', 'pulls', {'title': title, 'head': 'pilot/' + key, 'base': 'main',
                                 'body': 'Synthetic pull request for the ArcLight Signals pilot.'})
    state.setdefault('pulls', {})[key] = pull['number']


def run_step(name, state):
    if name == 'commit':
        on_main(); change('single commit'); git('push', '-q', 'origin', 'main')
    elif name in ('commits2', 'commits3', 'burst5'):
        count = {'commits2': 2, 'commits3': 3, 'burst5': 5}[name]
        on_main()
        for index in range(count):
            change(f'commit {index + 1} of {count} in one push')
        git('push', '-q', 'origin', 'main')
    elif name == 'pr_open_a':
        open_pull(state, 'a', 'Pilot pull request A (opened, updated, closed)')
    elif name == 'pr_update_a':
        git('fetch', '-q', 'origin', 'pilot/a'); git('checkout', '-q', '-B', 'pilot/a', 'origin/pilot/a')
        change('pull request a: second change', 'notes/pull-a.txt'); git('push', '-q', 'origin', 'pilot/a')
    elif name == 'pr_close_a':
        api('PATCH', f"pulls/{state['pulls']['a']}", {'state': 'closed'})
    elif name == 'pr_open_b':
        open_pull(state, 'b', 'Pilot pull request B (opened, merged)')
    elif name == 'pr_merge_b':
        api('PUT', f"pulls/{state['pulls']['b']}/merge", {'merge_method': 'merge'})
    elif name == 'force_push':
        # Replace the newest commit on main (the hour-10 commit, already observed) with another.
        on_main()
        replaced = git('rev-parse', 'HEAD', capture=True)
        git('reset', '-q', '--hard', 'HEAD~1')
        change('replacement for a force-pushed commit')
        git('push', '-q', '--force', 'origin', 'main')
        state['forcePushReplaced'] = replaced
    elif name == 'tag':
        on_main(); git('tag', '-a', 'v0.1.0-pilot', '-m', 'pilot tag'); git('push', '-q', 'origin', 'v0.1.0-pilot')
    elif name == 'pr_open_c':
        open_pull(state, 'c', 'Pilot pull request C (opened, retitled, closed)')
    elif name == 'pr_retitle_c':
        api('PATCH', f"pulls/{state['pulls']['c']}", {'title': 'Pilot pull request C (retitled)'})
    elif name == 'pr_close_c':
        api('PATCH', f"pulls/{state['pulls']['c']}", {'state': 'closed'})
    else:
        raise SystemExit('unknown step ' + name)


def main():
    action = sys.argv[1] if len(sys.argv) == 2 else ''
    state = read_state()
    if action == 'start':
        if state is not None:
            raise SystemExit('the pilot activity has already started at ' + state['start'])
        start = datetime.now(timezone.utc).replace(microsecond=0)
        write_state({'start': start.strftime('%Y-%m-%dT%H:%M:%SZ'),
                     'activeUntil': (start + timedelta(hours=ACTIVE_HOURS)).strftime('%Y-%m-%dT%H:%M:%SZ'),
                     'done': []})
        print(json.dumps({'started': start.isoformat()}))
        return
    if action != 'step':
        raise SystemExit('name one action: start or step')
    if state is None:
        print(json.dumps({'idle': 'not started'}))
        return
    now = datetime.now(timezone.utc)
    start = datetime.strptime(state['start'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
    if now >= start + timedelta(hours=ACTIVE_HOURS):
        print(json.dumps({'idle': 'finished', 'done': len(state['done'])}))
        return
    hours = (now - start).total_seconds() / 3600
    performed = []
    for index, (hour, name) in enumerate(SCHEDULE):
        if len(performed) == MAX_STEPS_PER_RUN:
            break
        if hour <= hours and index not in {entry['index'] for entry in state['done']}:
            run_step(name, state)
            state['done'].append({'index': index, 'step': name, 'hour': hour, 'at': utc(),
                                  'main': git('ls-remote', 'origin', 'refs/heads/main', capture=True).split()[0]})
            performed.append(name)
            write_state(state)
            time.sleep(2)
    print(json.dumps({'hours': round(hours, 2), 'performed': performed, 'done': len(state['done'])}))


if __name__ == '__main__':
    main()
