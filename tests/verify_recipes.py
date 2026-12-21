"""Run every built-in recipe through both GPIO simulations. Output stays in out/."""
from concurrent.futures import ThreadPoolExecutor
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote
import argparse
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ink.documents import compose_document
from ink.recipes import LIBRARY, expand
from ink.proof import Bench, compare


def gallery(dest, names):
    """Group successful pages from this run into an offline contact sheet."""
    groups = {}
    count = strokes = 0
    for name in dict.fromkeys(names):
        group = LIBRARY[name]['group']
        cards = groups.setdefault(group, [])
        pages = compose_document(expand({'name': name})).info['pages']
        for page in range(1, pages + 1):
            stem = f'{name}-{page}'
            report = json.loads((dest / f'{stem}.json').read_text(encoding='utf-8'))
            result = report['result']
            if not report['comparison']['verified']:
                raise ValueError(stem)
            count += 1
            strokes += result['strokes']
            title = escape(name) + (f' · {page}/{pages}' if pages > 1 else '')
            path = quote(stem)
            cards.append(f'<figure><a href="{path}.png"><img loading="lazy" src="{path}.png" alt="{title}"></a>'
                         f'<figcaption>{title}<a href="{path}.json">{result["strokes"]} 笔 · 核验记录</a></figcaption></figure>')
    html = ['''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>InkRail · 模拟书写图册</title>
<style>
body{background:#f3f5f4;color:#153833;font:16px/1.6 system-ui,sans-serif;margin:3vw auto;width:min(92%,1440px)}
h1{font-size:clamp(22px,3vw,36px);margin-bottom:0}h2{margin:2em 0 .7em}nav{display:flex;gap:1em;flex-wrap:wrap}
a{color:#186254;text-underline-offset:4px}section{display:grid;gap:20px;grid-template-columns:repeat(auto-fill,minmax(min(360px,100%),1fr))}
figure{margin:0}img{display:block;width:100%;aspect-ratio:1;object-fit:contain;background:#eee;box-shadow:0 1px 4px #0002}
figcaption{display:flex;justify-content:space-between;align-items:center;margin:.6em 0}figcaption a{font-size:13px}
</style><h1>InkRail · 模拟书写图册</h1>''',
            f'<p>{len(set(names))} 个模板 · {count} 页 · {strokes:,} 笔　点击查看原尺寸。仅显示实际模拟落墨，不含底纸。</p>',
            '<nav>'+''.join(f'<a href="#g{i}">{escape(k)}</a>' for i,k in enumerate(groups))+'</nav>']
    for i,(group,cards) in enumerate(groups.items()):
        html.extend([f'<h2 id="g{i}">{escape(group)}</h2><section>', *cards, '</section>'])
    (dest / 'index.html').write_text('\n'.join(html) + '</html>', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers',type=int,default=2)
    parser.add_argument('names',nargs='*')
    args = parser.parse_args()
    dest = Path('out/recipes')
    dest.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=dest) as temp, ThreadPoolExecutor(max_workers=args.workers) as pool:
        bench = Bench(temp)

        def verify(name):
            try:
                spec = expand({'name':name})
                first = compose_document(spec)
                for i in range(1,first.info['pages']+1):
                    page = first if i==1 else compose_document(spec | dict(page=i))
                    proof = bench.imprint(page,preview=True)
                    result = bench.imprint(page)
                    check = compare(proof,result)
                    record = dict(name=name,page=i,proof=proof.report,result=result.report,comparison=check)
                    (dest/f'{name}-{i}.json').write_text(json.dumps(record,ensure_ascii=False),encoding='utf-8')
                    (dest/f'{name}-{i}.png').write_bytes(result.png)
                    print(name,i,check['verified'],result.report['deviation'],flush=True)
                    if not check['verified']:
                        return name
            except Exception as exc:
                print(name,repr(exc),flush=True)
                return name

        names = list(dict.fromkeys(args.names or LIBRARY))
        failures = list(filter(None,pool.map(verify,names)))
        if failures:
            raise SystemExit('Failed: '+', '.join(failures))
        gallery(dest, names)


if __name__=='__main__':
    main()
