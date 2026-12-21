"""Check the exact Git index, including blobs staged with `git add -f`."""
from hashlib import sha256
from pathlib import Path, PurePosixPath
import posixpath
import re
import subprocess


# Only reviewed README assets may bypass the source-only checks. Changing a
# release means reviewing its frames and metadata before updating these pins.
MEDIA = {
    'docs/media/InkRail-R2S.jpg': '6d5b6c23da32a6c810fc4380284d5e84df530f9749dc5ff8edf8ecd36c064a80',
    'docs/media/InkRail-R2S.mp4': 'd6c86e60234b747a4029c38f072f879fdf50941339bcd9356a906ff54a5a2a79',
}


def git(*args):
    return subprocess.check_output(['git', *args])


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def read_index():
    require(Path(git('rev-parse', '--show-toplevel').decode().strip()).resolve() == Path.cwd(),
            'Run from this repository root.')
    index = {}
    for record in git('ls-files', '-s', '-z').split(b'\0'):
        if not record:
            continue
        meta, name = record.decode().split('\t', 1)
        mode, oid, stage = meta.split()
        require(mode == '100644' and stage == '0', f'Unexpected file mode or conflict: {name}')
        raw = git('cat-file', 'blob', oid)
        if name in MEDIA:
            require(sha256(raw).hexdigest() == MEDIA[name], f'Unreviewed README asset: {name}')
            index[name] = None
            continue
        require(b'\0' not in raw and len(raw) < 256 * 1024, f'Binary or oversized: {name}')
        index[name] = raw.decode('utf-8')
    return index


def allowed_files(text):
    rules = [s for s in text.splitlines() if s and not s.startswith('#')]
    require(rules and rules[0] == '*', 'A default deny rule is required.')
    files = set()
    for rule in rules[1:]:
        require(re.fullmatch(r'!/(?:[.\w-]+/)*[.\w-]+/?',rule) and
                '..' not in rule and '/./' not in rule, 'Only literal repository paths are allowed.')
        if not rule.endswith('/'):
            files.add(rule[2:])
    return files


def check_list(index):
    files = allowed_files(index['.gitignore'])
    require(files == set(index), 'Index differs from allowlist: '+str(sorted(files ^ set(index))))
    require({name for name in index if name.startswith('docs/media/')} == MEDIA.keys(),
            'Unexpected or missing README media.')
    probes = ['docs/retail.csv','docs/r2-retail.csv','docs/r2-scenarios.csv','docs/budget.md',
              'film/bake.py', 'film/stage.py', 'out/InkRail-R2S.mp4', 'docs/media/draft.mp4',
              'out/demo.png', 'results/private.csv', '.env', 'web/draft.txt', 'board/sdkconfig',
              'ink/__pycache__/job.pyc', '.venv/config', 'docs/report.json', 'tests/sample.ink2']
    ignored = git('check-ignore','--no-index','--',*probes).decode().splitlines()
    require(ignored == probes, 'Ignore rules failed the private-file checks.')


LOCAL = re.compile(r'(?i)(?<![\w])(?:[a-z]:[\\/]|file:/{2}|/(?:home|users|mnt|private|tmp)/)|'
                   r'[\w.+-]+@[\w.-]+\.[a-z]{2,}|-----BEGIN [\w ]*PRIVATE KEY-----')
# Git ignore rules only filter filenames. Reject shopping links even in
# allowlisted source or documentation, including protocol-relative URLs.
SHOP = re.compile(r'(?i)(?<![\w-])(?:[\w-]+\.)*(?:taobao|taouq|tmall|jd|jlcfa|1688|aliexpress|'
                  r'pinduoduo|yangkeduo|amazon|ebay|suning|banggood|lceda|lcsc)\.com\b|'
                  r'(?:\b(?:tb\.cn|tb\.com|m\.tb\.cn|tmall\.hk|jd\.hk|pdd\.cn)\b)')
PARENT = re.compile(r'''(?<![.\w])(?:\.\.[/\\])+(?:[\w.-]+[/\\]?)*''')


def audit():
    index = read_index()
    check_list(index)
    for name, text in index.items():
        if text is None:
            continue
        require(not SHOP.search(text), f'External product link: {name}')
        require(not LOCAL.search(text), f'Local path or sensitive content: {name}')
        base = str(PurePosixPath(name).parent)
        for ref in PARENT.findall(text):
            target = posixpath.normpath(posixpath.join(base, ref.replace('\\','/')))
            require('..' not in PurePosixPath(target).parts, f'Path leaves repository: {name}')
        if name.endswith('.md'):
            for ref in re.findall(r'\]\(([^)]+)\)', text):
                if ref.startswith(('https://','#')):
                    continue
                target = posixpath.normpath(posixpath.join(base,ref.split('#')[0]))
                require(target in index or any(f.startswith(target+'/') for f in index),
                        f'Untracked link in {name}: {ref}')
    print(f'Index OK: {len(index)-len(MEDIA)} UTF-8 files, {len(MEDIA)} verified assets; ignore probes and links OK.')


if __name__ == '__main__':
    audit()
