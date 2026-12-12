#!/usr/bin/env python3
"""Summarise external-LLM token/cost artifacts for a generation run."""
import argparse, json
from pathlib import Path

def usage_by_provider(run):
    data={}
    for path in sorted(run.rglob('llm-usage.json')):
        for provider,rows in json.loads(path.read_text(encoding='utf-8')).items():
            data.setdefault(provider,[]).extend(rows)
    for path in sorted(run.rglob('*.usage.json')):
        usage=json.loads(path.read_text(encoding='utf-8'))
        label=path.relative_to(run).as_posix().removesuffix('.usage.json')
        calls=usage.get('calls',[usage])
        for i,row in enumerate(calls,1):
            stage=f'{label} chunk {i}' if 'calls' in usage else label
            data.setdefault('gemini',[]).append({**row,'stage':stage})
    return data

def main(argv=None):
    ap=argparse.ArgumentParser()
    ap.add_argument('run',help='common run directory containing author and critic usage artifacts')
    args=ap.parse_args(argv)
    data=usage_by_provider(Path(args.run))
    if not data:
        ap.error('no usage artifacts found beneath the run directory')
    totals={}
    for provider,rows in data.items():
        tokens=sum(int(r.get('total_tokens') or 0) for r in rows)
        cost=sum(float(r.get('cost') or 0) for r in rows)
        totals[provider]={'calls':len(rows),'total_tokens':tokens,'cost':cost}
        print(f'{provider}: {len(rows)} call(s) · {tokens} token(s)' + (f' · ${cost:.4f}' if cost else ''))
        for row in rows:
            label=row.get('stage','call')+(f" attempt {row['attempt']}" if row.get('attempt') else '')
            print(f'  {label}: {row.get("total_tokens")} token(s) · input {row.get("prompt_tokens")}'
                  f' · output {row.get("completion_tokens")}'
                  + (f' · ${row["cost"]:.6f}' if row.get("cost") is not None else ' · cost not reported'))
    print('total: '+str(sum(x['total_tokens'] for x in totals.values()))+' token(s)' + (f" · ${sum(x['cost'] for x in totals.values()):.4f}" if any(x['cost'] for x in totals.values()) else ''))
    return 0

if __name__=='__main__':
    raise SystemExit(main())
