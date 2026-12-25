#!/usr/bin/env python3
"""Compile a writer-safe external-LLM context bundle for vibhaga-qgen.

The output is a prompt artifact plus a manifest. It deliberately uses
scope-cards.py writer-safe commands; it never exposes worked examples,
exercises, activities, or production fixture data in this repository.
"""
import argparse, hashlib, json, os, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SECTIONS = [
    ('AGENTS.md', '## Generation rules', '## Session discipline'),
    ('skills/generate/SKILL.md', '## 0. Non-negotiables', '## 1. Stable facts'),
    ('skills/generate/SKILL.md', '### Copy check', '### Difficulty bands'),
    ('skills/generate/SKILL.md', '### Difficulty bands', '### Room left'),
    ('skills/creative-signals/SKILL.md', '## 3. Keep a signal', '## 8. Question description length'),
    ('skills/author-question-text/SKILL.md', '## 0. Non-negotiables', '## 1a.'),
    ('skills/author-question-text/SKILL.md', '### 3.4', '## 5. Writing'),
    ('skills/author-question-text/SKILL.md', '## 5. Writing', '## Writing natural Sinhala'),
    ('skills/author-question-text/SKILL.md', '## Writing natural Sinhala', '## 6. Traps'),
    ('skills/author-question-text/SKILL.md', '## 6a. What you emit', '## 7. Verify'),
    ('skills/author-question-answers/SKILL.md', '## 0. Non-negotiables', '## 1. Stable facts'),
    ('skills/author-question-answers/SKILL.md', '## 3. Independent', '## 4. Fitting'),
    ('skills/author-question-answers/SKILL.md', '### 4.1 `approach`', '### ⚠️ 4.1a'),
    ('skills/author-question-answers/SKILL.md', '### ⭐ 4.1c', '### 4.2 `final`'),
    ('skills/author-question-answers/SKILL.md', '### 4.2 `final`', '### 4.3 Where'),
    ('skills/author-question-answers/SKILL.md', '### 4.5 ⭐', '## 5. Traps'),
]

def corpus_root():
    p = os.environ.get('VIBHAGA_CORPUS')
    if p: return Path(p).resolve()
    return (ROOT.parent / 'Vibhaga-Maths-Corpus').resolve()

def excerpt(rel, start, end):
    text = (ROOT / rel).read_text(encoding='utf-8')
    i = text.find(start)
    if i < 0: raise SystemExit(f'missing section start {start!r} in {rel}')
    j = text.find(end, i + len(start)) if end else -1
    if j < 0: j = len(text)
    return text[i:j].strip()

def run_scope(args):
    env = os.environ.copy()
    env['VIBHAGA_CORPUS'] = str(corpus_root())
    return subprocess.run(args, cwd=ROOT, env=env, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, check=True).stdout.strip()

def brief(card, grade):
    text = run_scope(['python3', 'tools/scope-cards.py', 'brief', card, '--grade', str(grade), '--writer'])
    return '\n'.join(line for line in text.splitlines()
                     if not line.lstrip().startswith(('grounds:', 'examples/exercises/activities:')))

def lesson_section(card, grade, section):
    text = run_scope(['python3', 'tools/scope-cards.py', 'lesson', card, '--grade', str(grade), '--section', section])
    if re.fullmatch(r'[\d.]+', section):
        pattern = r'[ \t]*\.[ \t]*'.join(map(re.escape, section.split('.'))) + r'(?:[ \t]+[^\r\n]*)?'
    else:
        pattern = r'[ \t]+'.join(map(re.escape, section.split())) + r'[ \t]*'
    heading = re.search(rf'^#{{1,6}}[ \t]+{pattern}$', text, re.M)
    if heading is None:
        raise SystemExit(f'selected section {section} has no matching lesson heading')
    return heading[0]

def parse_sections(values):
    """Numbers may share one comma-separated value; anything else is one whole heading."""
    out=[]
    for value in [values] if isinstance(values,str) else values or []:
        numbers=re.fullmatch(r'[\d.,\s]+', value)
        out.extend(x.strip() for x in (value.split(',') if numbers else [value]) if x.strip())
    return out

def default_sections(brief_text):
    """Every numbered section, or every heading when the lesson numbers none (the 2027 books)."""
    out=[]
    for line in brief_text.splitlines():
        m=re.match(r'\s+(\d+\.\d+)\s', line)
        if m and m.group(1) not in out: out.append(m.group(1))
    if not out:
        listed=re.search(r'^sections \(\d+\):\n((?:  .*(?:\n|$))*)', brief_text, re.M)
        out=list(dict.fromkeys(re.findall(r'^  — (.+)$', listed[1], re.M))) if listed else []
    return out

def slugify(text, words=5):
    toks=re.findall(r'[a-z0-9]+',text.lower())
    stop={'the','a','an','and','or','of','in','on','is','are','was','were','about','with','by'}
    toks=[x for x in toks if x not in stop and len(x)>1]
    return '-'.join(toks[:words]) or 'signal'

def signal_key_map(signals_text, *, include_fact=False):
    rows=[]; urls={}
    for line in signals_text.splitlines():
        if not line.startswith('|') or '---' in line or 'S#' in line: continue
        cells=[c.strip() for c in line.strip().strip('|').split('|')]
        if len(cells)<4 or not re.fullmatch(r'S\d+',cells[0]): continue
        sid,fact,source=cells[0],cells[2],cells[3]
        m=re.search(r'https?://[^\s|]+',source)
        if m: url=m.group(0).rstrip('.,')
        else:
            ref=re.search(r'S\d+',source)
            url=urls.get(ref.group(0),'') if ref else ''
        urls[sid]=url
        rows.append({'signal_id':sid,'signal_source_url':url,'signal_key':sid.lower()+'-'+slugify(fact)})
        if include_fact:
            rows[-1]['fact'] = fact
    return rows

def parse_mix(spec):
    if not spec: return {'easy': 2, 'medium': 5, 'hard': 3}
    out={}
    for part in spec.split(','):
        k,v=part.strip().split('=',1)
        out[k.strip().lower()]=int(v)
    if set(out) != {'easy','medium','hard'}:
        raise SystemExit('--difficulty-mix must contain easy=,medium=,hard=')
    return out

def parse_cards(spec):
    bindings = [re.fullmatch(r'([A-Za-z0-9_-]+)=(\d+)', x) for x in spec.split(',')]
    if not all(bindings):
        raise SystemExit('--card must use KEY=NN bindings')
    return [m.groups() for m in bindings]

def sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()

def build(args):
    cards=parse_cards(args.cards)
    if len(cards)!=1:
        raise SystemExit('llm-context v1 supports one lesson card per external draft batch')
    lesson_key, card=cards[0]
    b=brief(card,args.grade)
    sections=parse_sections(args.sections) or default_sections(b)
    if not sections:
        raise SystemExit('could not infer lesson sections; pass --sections 1.1,1.2 or --sections "<heading>"')
    lesson_parts=[]
    for sec in sections:
        lesson_parts.append(f'## Writer-safe lesson section {sec}\n\n'+lesson_section(card,args.grade,sec))
    skill_sections=[]
    for rel,start,end in SECTIONS:
        body=excerpt(rel,start,end)
        skill_sections.append(f'## RULE EXCERPT: `{rel}` — `{start}`\n\n{body}')
    optional=[]
    signal_rows=[]
    for flag,label in [('plan','APPROVED SIGNAL-ANCHORED PLAN'),('signals','CREATIVE SIGNALS'),('dedup','DEDUP / DO-NOT-COPY CONSTRAINTS'),('notes','LESSON SHORT NOTES')]:
        path=getattr(args,flag)
        if path:
            p=Path(path)
            if not p.exists(): raise SystemExit(f'{flag} file missing: {path}')
            text=p.read_text(encoding='utf-8')
            optional.append((label,text,str(path)))
            if flag=='signals': signal_rows=signal_key_map(text)
    mix=parse_mix(args.difficulty_mix)
    count=args.count or sum(mix.values())
    if count != sum(mix.values()):
        raise SystemExit('--count must equal the sum of --difficulty-mix')
    task={
        'grade': args.grade, 'card': card, 'lesson_key': lesson_key, 'lesson_id': args.lesson_id,
        'count': count, 'difficulty_mix': mix, 'medium': args.medium,
        'question_description_length': getattr(args,'question_description_length','small'),
        'sections': sections, 'task': args.task or 'Generate original practice questions anchored to the approved plan.',
    }
    prompt=[]
    prompt.append('# EXTERNAL LLM CONTEXT BUNDLE — VIBHAGA QGEN\n')
    prompt.append('## Immutable precedence\n\nThe qgen rules below outrank every stylistic preference, JSON convenience, or model habit. If anything conflicts, follow qgen rules. Your output is an untrusted draft: it will be mechanically validated, independently criticised, visually checked, and rejected if it violates these rules. Never copy lesson worked examples, exercises, activities, or published/live question task chains.')
    prompt.append('## GENERATION TASK\n\n```json\n'+json.dumps(task,ensure_ascii=False,indent=2)+'\n```')
    prompt.append('## SCOPE-CARD BRIEF — WRITER-SAFE\n\n'+b)
    prompt.extend(skill_sections)
    prompt.extend(lesson_parts)
    for label,text,path in optional:
        prompt.append(f'## {label}\n\nSource artifact: `{path}`\n\n{text}')
        if label=='CREATIVE SIGNALS' and signal_rows:
            prompt.append('## SIGNAL KEY MAP — COPY THESE FIELDS EXACTLY\n\n```json\n'+json.dumps(signal_rows,ensure_ascii=False,indent=2)+'\n```')
    prompt.append('## FINAL OUTPUT CONTRACT\n\nReturn only the strict JSON schema requested by the caller. Every English student-facing field must have a corresponding `_si` field after translation. Do not include internal validation metadata in `content.yaml`; the caller stores provenance separately.')
    full='\n\n---\n\n'.join(prompt).strip()+'\n'
    outdir=Path(args.out or args.run)
    outdir.mkdir(parents=True,exist_ok=True)
    context_path=outdir/'llm-context.md'
    manifest_path=outdir/'llm-context-manifest.json'
    context_path.write_text(full,encoding='utf-8')
    translation_parts=[
        '# EXTERNAL LLM TRANSLATION CONTEXT — VIBHAGA QGEN',
        '## Immutable precedence\n\nSinhala must be natural Sri Lankan textbook language and must obey the qgen bilingual, terminology, unit-notation and layout rules exactly. Mathematical meaning and notation never change.',
        '## SCOPE-CARD BRIEF — WRITER-SAFE\n\n'+b,
        '## RULE EXCERPT: bilingual and layout rules\n\n'+excerpt('AGENTS.md','## Generation rules','## Session discipline'),
        '## RULE EXCERPT: writing natural Sinhala\n\n'+excerpt('skills/author-question-text/SKILL.md','## Writing natural Sinhala','## 6. Traps'),
        '## RULE EXCERPT: answer layout and final style\n\n'+excerpt('skills/author-question-answers/SKILL.md','### ⭐ 4.1c','### 4.3 Where'),
    ]
    for label,text,path in optional:
        if label=='LESSON SHORT NOTES': translation_parts.append('## LESSON SHORT NOTES\n\n'+text)
    translation_context='\n\n---\n\n'.join(translation_parts).strip()+'\n'
    translation_path=outdir/'llm-translation-context.md'
    translation_path.write_text(translation_context,encoding='utf-8')
    manifest={
        'schema_version': 1,
        'grade': args.grade, 'card': card, 'lesson_key': lesson_key, 'lesson_id': args.lesson_id,
        'medium': args.medium, 'sections': sections, 'difficulty_mix': mix,
        'count': count, 'bytes': len(full.encode('utf-8')), 'sha256': sha(full),
        'rule_excerpts': [{'path':r,'start':s} for r,s,_ in SECTIONS],
        'translation_context': {'path': str(translation_path), 'bytes': len(translation_context.encode('utf-8')), 'sha256': sha(translation_context)},
        'optional_inputs': [{'label':x[0],'path':x[2]} for x in optional],
        'signal_key_map': signal_rows,
    }
    manifest_path.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'{context_path} · {manifest["bytes"]} bytes · sha256 {manifest["sha256"][:12]}')
    print(manifest_path)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--run',required=True)
    ap.add_argument('--grade',type=int,choices=range(6,12),required=True)
    ap.add_argument('--card',dest='cards',required=True,help='card mapping such as L01=01')
    ap.add_argument('--lesson-id',required=True)
    ap.add_argument('--medium',default='sinhala',choices=['sinhala','english'])
    ap.add_argument('--count',type=int,required=True)
    ap.add_argument('--difficulty-mix',required=True)
    ap.add_argument('--question-description-length',type=str.lower,choices=['small','medium','large'],default='small')
    ap.add_argument('--sections',action='append',help='comma-separated section numbers, or one whole heading for a section without a number (repeatable); default all headings in scope brief')
    ap.add_argument('--plan')
    ap.add_argument('--signals')
    ap.add_argument('--dedup')
    ap.add_argument('--notes', help='writer-safe teaching summaries, without examples, exercises, activities or grounds')
    ap.add_argument('--task')
    ap.add_argument('--out')
    build(ap.parse_args())

if __name__=='__main__': main()
