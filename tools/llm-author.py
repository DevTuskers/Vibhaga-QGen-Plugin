#!/usr/bin/env python3
"""External-LLM draft authoring for vibhaga-qgen.

Gemini drafts English and Sinhala. The output is an untrusted content.yaml draft
that must still pass the ordinary qgen gates, independent critics, visual checks,
and flagged-only publish proofs.
"""
import argparse, copy, importlib.util, json, re, subprocess, sys, time, uuid
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from _gemini import call_gemini, save_json
from stem_quality import DESCRIPTION_RANGES, description_target

PART = {
    'type':'object','additionalProperties':False,
    'required':['label','text','approach','final','check','level'],
    'properties':{
        'label':{'type':'string'}, 'text':{'type':'string'},
        'approach':{'type':'string'}, 'final':{'type':'string'},
        'check':{'type':'string'}, 'level':{'type':'string','enum':['R','M','H']},
    },
}
GEN_SCHEMA = {
    'type':'object','additionalProperties':False,'required':['questions'],
    'properties':{'questions':{'type':'array','items':{
        'type':'object','additionalProperties':False,
        'required':['n','difficulty','signal_id','signal_source_url','signal_key','task_chain','stem','parts','diagram_candidate','diagram_reason','diagram_targets','imperative_alignment','self_audit'],
        'properties':{
            'n':{'type':'integer'},
            'difficulty':{'type':'string','enum':['easy','medium','hard']},
            'signal_id':{'type':'string'}, 'signal_source_url':{'type':'string'}, 'signal_key':{'type':'string'},
            'task_chain':{'type':'string'}, 'stem':{'type':'string'},
            'parts':{'type':'array','items':PART},
            'approach':{'type':'string'}, 'final':{'type':'string'}, 'check':{'type':'string'},
            'level':{'type':'string'}, 'diagram_candidate':{'type':'boolean'}, 'diagram_reason':{'type':'string'},
            'diagram_targets':{'type':'array','items':{'type':'string'}},
            'imperative_alignment':{'type':'string'}, 'self_audit':{'type':'string'},
        }}}},
}
TR_PART = {
    'type':'object','additionalProperties':False,
    'required':['label','text_si','approach_si','final_si'],
    'properties':{'label':{'type':'string'},'text_si':{'type':'string'},'approach_si':{'type':'string'},'final_si':{'type':'string'}},
}
TRANSLATION_SCHEMA = {
    'type':'object','additionalProperties':False,'required':['questions'],
    'properties':{'questions':{'type':'array','items':{
        'type':'object','additionalProperties':False,
        'required':['n','stem_si','parts','approach_si','final_si'],
        'properties':{'n':{'type':'integer'},'stem_si':{'type':'string'},'parts':{'type':'array','items':TR_PART},'approach_si':{'type':'string'},'final_si':{'type':'string'}},
    }}},
}

def normalize(x):
    if isinstance(x,dict):
        out={k:normalize(v) for k,v in x.items()}
        for k,v in list(out.items()):
            if k=='label' and isinstance(v,str):
                m=re.fullmatch(r'\(?([a-z])(?:\)|\.)?',v.strip())
                if m: out[k]=m.group(1)
        return out
    if isinstance(x,list): return [normalize(v) for v in x]
    if isinstance(x,str): return x.replace('\\u2014','—')
    return x

def check_tool():
    spec=importlib.util.spec_from_file_location('vibhaga_check_answers',ROOT/'tools/check-answers.py')
    mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod

def spatial_tool():
    spec=importlib.util.spec_from_file_location('vibhaga_spatial_load',ROOT/'tools/assess-spatial-load.py')
    mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod

def leaves(q):
    return q.get('parts') or [q]

BRIDGE_MATH = re.compile(r'(?<!\\)(\$\$|\$)(?!\$)(.+?)(?<!\\)\1(?!\$)', re.S)
BRIDGE_POWER = re.compile(r'\^\s*(?:\{[^{}]+\}|\w)|[²³]')
BRIDGE_UNIT_POWER = rf'(?:{BRIDGE_POWER.pattern})?'
BRIDGE_METRE = rf'(?:\\(?:text|mathrm)\{{\s*m{BRIDGE_UNIT_POWER}\s*\}}|m){BRIDGE_UNIT_POWER}(?!\w)'
BRIDGE_INLINE_UNIT = re.compile(r'(?<=[\d}\])²³])(?:\s|\\[,;! ]|~)*' + BRIDGE_METRE)

def has_square_bridge(leaf, area=None):
    opening = re.split(r'\n\s*\n', (leaf.get('approach') or '').strip(), maxsplit=3)[:3]
    for paragraph in opening:
        for span in BRIDGE_MATH.finditer(paragraph):
            equation, units = BRIDGE_INLINE_UNIT.subn('', span[2])
            if not units and not re.match(rf'\s*{BRIDGE_METRE}', paragraph[span.end():]):
                continue
            operands = BRIDGE_POWER.sub('', equation)
            has_root_or_power = operands != equation or re.search(r'\\sqrt(?![a-zA-Z])|√', equation)
            if '=' not in equation or not has_root_or_power:
                continue
            if not re.search(r'\d', operands):
                continue
            if area is not None and not re.search(rf'(?<![\w.]){area}(?![\w.])', operands):
                continue
            return True
    return False

def signal_map_from_context(context):
    m=re.search(r'## SIGNAL KEY MAP[^\n]*\n\n```json\n(.*?)\n```',context,re.S)
    if not m: return {}
    try: return {x['signal_id']:x for x in json.loads(m.group(1))}
    except Exception: return {}

def validate_generation(data,args,checker,signal_map=None):
    errors=[]
    spatial=spatial_tool()
    qs=data.get('questions',[])
    if len(qs)!=args.count: errors.append(f'expected {args.count} questions, got {len(qs)}')
    want=parse_mix(args.difficulty_mix)
    got={k:0 for k in want}
    for q in qs: got[q.get('difficulty','')]=got.get(q.get('difficulty',''),0)+1
    if got!=want: errors.append(f'difficulty mix mismatch: expected {want}, got {got}')
    ns=[q.get('n') for q in qs]
    if sorted(ns)!=list(range(1,args.count+1)): errors.append('question numbers must be exactly 1..N')
    sigs=[q.get('signal_id') for q in qs]
    if len(set(sigs))!=len(sigs): errors.append('signal_id values must be distinct')
    multipart=0
    for q in qs:
        n=q.get('n'); diff=q.get('difficulty'); parts=q.get('parts') or []
        if parts:
            multipart+=1
            expected=[chr(ord('a')+i) for i in range(len(parts))]
            labels=[p.get('label') for p in parts]
            if labels!=expected: errors.append(f'Q{n}: part labels must be exactly {expected}, got {labels}')
        if diff=='medium' and not (2 <= len(parts) <= 3): errors.append(f'Q{n}: medium must have 2-3 leaf parts, got {len(parts)}')
        if diff=='hard':
            if len(parts)!=3: errors.append(f'Q{n}: hard must have exactly 3 leaf parts, got {len(parts)}')
            elif parts[-1].get('level')!='H': errors.append(f'Q{n}: hard final leaf must be H')
            for i,p in enumerate(parts):
                if p.get('level')=='R' and i!=0: errors.append(f'Q{n}: R leaf after part (a) in hard question')
        if parts and (q.get('approach') or q.get('final')): errors.append(f'Q{n}: multipart top-level approach/final must be empty')
        if not parts and not all(q.get(k) for k in ('approach','final','check')): errors.append(f'Q{n}: single-part needs approach/final/check')
        if type(q.get('diagram_candidate')) is not bool or not (q.get('diagram_reason') or '').strip():
            errors.append(f'Q{n}: missing explicit diagram decision or reason')
        if not q.get('imperative_alignment'):
            errors.append(f'Q{n}: missing imperative alignment')
        targets=q.get('diagram_targets')
        if (not isinstance(targets, list) or bool(targets) is not q.get('diagram_candidate')
                or any(not isinstance(t, str) or t not in ['stem', *(p.get('label') for p in parts)] for t in targets)):
            errors.append(f'Q{n}: diagram_targets must name the stem or affected part labels when a figure is needed')
            targets=[]
        if 'stem' not in targets:
            stem=q.get('stem') or ''
            task,setup=('',stem) if parts else (stem,'')
            reason=spatial.required_figure_reason(task,args.grade,setup=setup)
            if reason:
                errors.append(f'Q{n}: needs a question/part figure at the stem because {reason}')
            for part in parts:
                label=part.get('label')
                if label not in targets:
                    reason=spatial.required_figure_reason(part.get('text') or '',args.grade,setup=stem)
                    if reason:
                        errors.append(f'Q{n}.{label}: needs a question/part figure because {reason}')
        joined=json.dumps(q,ensure_ascii=False).lower()
        if re.search(r'\b(dummy|placeholder|todo|lorem ipsum)\b',joined): errors.append(f'Q{n}: contains dummy/placeholder output')
        if not re.match(r'^https?://',q.get('signal_source_url','')): errors.append(f'Q{n}: signal_source_url is not http(s)')
        if not re.match(r'^s\d+-[a-z0-9-]+$',q.get('signal_key','')): errors.append(f'Q{n}: signal_key must be s<k>-slug')
        sm=(signal_map or {}).get(q.get('signal_id'))
        if sm and (q.get('signal_source_url')!=sm.get('signal_source_url') or q.get('signal_key')!=sm.get('signal_key')):
            errors.append(f'Q{n}: signal fields do not exactly match SIGNAL KEY MAP for {q.get("signal_id")}')
        stem=(q.get('stem') or '')
        lower=stem.lower()
        tasktext=(stem.split('\n\n')[-1]+' '+' '.join((p.get('text') or '') for p in parts)).lower()
        if ('asks whether' in lower or 'wants to know whether' in lower or 'asked whether' in lower) and not re.search(r'(whether|\?)',tasktext):
            errors.append(f'Q{n}: narrative whether-question not explicitly restated as a task')
        if re.search(r'\b(asks|wants|needs|claims)\b',lower) and not re.search(r'\b(simplify|state|write|find|calculate|determine|show|explain|decide|classify|does|is)\b',tasktext):
            errors.append(f'Q{n}: no explicit imperative/question task matches narrative ask')
        if 'exact decimal type' in lower and ('not a rounded answer' in lower or 'no rounded answer' in lower):
            errors.append(f'Q{n}: logically mismatched exact decimal/rounded qualifier')
        for leaf in leaves(q):
            label=leaf.get('label','')
            where=f'Q{n}.{label}' if parts else f'Q{n}'
            expr=(leaf.get('check') or '').strip()
            if checker.NONE_CHECK.match(expr):
                if '\\u2014' in expr: errors.append(f'{where}: check contains literal unicode escape')
                continue
            try: _tree,ok=checker.evaluate_check(expr,where)
            except Exception as e: errors.append(f'{where}: invalid check {expr!r}: {e}'); continue
            if ok is not True: errors.append(f'{where}: check evaluates false: {expr!r}')
            if re.fullmatch(r'[0-9.\s()+\-*/%<>=!&|]+',expr) and not re.search(r'[+\-*/%]',expr):
                errors.append(f'{where}: check appears constant-only/non-computational')
        if 'square' in lower and 'area' in lower and 'side length' in lower:
            if not has_square_bridge(leaves(q)[0]):
                errors.append(f'Q{n}: missing explicit square-area bridge equation with units')
            if parts:
                areas=re.findall(r'area \$([0-9]+)\\ \\text\{m\}\^2\$',lower)
                for idx,leaf in enumerate(parts):
                    if idx < len(areas) and not has_square_bridge(leaf, areas[idx]):
                        errors.append(f'Q{n}.{leaf.get("label","")}: missing per-part square-area side bridge with units')
        if parts and 'rectangular' in lower and 'width' in lower and 'length' in lower:
            first='\n'.join((parts[0].get('approach') or '').splitlines()[:4]).lower()
            if not ('length' in first and ('width' in first or 'area' in first) and ('=' in first or 'divide' in first) and ('\\text{m}' in first or re.search(r'\bm\b',first))):
                errors.append(f'Q{n}.a: missing explicit rectangle area/width-to-length bridge with units')
        if parts and 'exact decimal type' in lower and ('rounded approximation' in lower or 'rounded answer' in lower):
            for leaf in parts:
                first=((leaf.get('approach') or '').split('\n\n')[0] or '').lower()
                if not ('\\frac' in first and ('=' in first or 'exact' in first)):
                    errors.append(f'Q{n}.{leaf.get("label","")}: exact-decimal part does not start from an exact fraction relationship')
    return errors

def generation_messages(context,args,feedback=None):
    system='''You are Gemini acting as a controlled draft writer inside vibhaga-qgen. The context bundle below is authoritative. Follow every qgen rule, especially scope-card exclusions, signal anchoring, accessible Sri Lankan contexts, bilingual-ready markdown, leaf-level checks, difficulty shape, exact mathematical logic, layout, and do-not-copy constraints.

You are drafting only; Devin will mechanically validate and independently criticise the result. Your output must be correct on the first pass. Use only writer-safe lesson sections supplied in the context. Do not use or mimic worked examples, exercises, activities, existing/live question chains, or facts not stated in the stem.

Additional pipeline rules:
- Compare stems across the whole batch, ignoring names and numbers. Vary the openings, sentence structures, and presentation of the task; changing only names, quantities or settings does not make a new stem template.
- Every narrative task intent must be explicitly restated as an imperative/question and mapped 1-to-1 in imperative_alignment.
- Start every approach, including each part, with the relevant rule in prose and one short sentence linking it to the givens before calculation. Define new symbols and restate a shared rule briefly when reused. Include units and justify discrete bounds by checking a neighbour or giving an equivalent argument.
- Formula/geometry bridge equations are explicit first steps with units; never jump from a geometric given to prime factorisation.
- For exact-value/exact-decimal chains, each relevant approach starts by restating the exact inherited relationship before division, simplification, classification, or evaluation.
- Use exact mathematical qualifiers; never pair exact with “not a rounded answer”.
- Decide diagram_candidate explicitly for every question using the grade spatial benchmark and the approved plan. Do not downgrade an approved figure. Set it true when geometry, a construction, a graph, angle/shape relations or spatial givens require a visual reference or scaffolding. Otherwise explain in diagram_reason why the givens are clear without a figure or why the drawing itself is the task. Give a specific reason in both cases. This draft does not draw the figure.
- Use diagram_targets: ["stem"] for a shared prompt figure, or list every part label needing its own figure. Use [] for text-only questions. A figure on one part is not visible in a sibling part.
- If a text-only part uses a table for spatial givens, explain in diagram_reason how that table supplies them, even if another part needs a figure.
- Follow the approved plan's signal assignments. A signal_id can appear only once across the entire batch, even across difficulty bands. Before returning, count distinct signal IDs: the count must equal the number of questions. Copy each signal_id, signal_source_url and signal_key exactly from the SIGNAL KEY MAP.
- For each computational leaf, write a check that independently computes the final from the givens, e.g. `7 * 4 == 28`, not `28 == 28`, `True`, prose or LaTeX. Check all numeric results in the final, not just an intermediate step. Use `none — reason` only when the leaf is pure classification or naming and computes nothing; give a reason of at least 10 characters after the dash.
- For school rounding use `round_half_up(value, ndigits)`: ties round away from zero, and negative ndigits round to tens, hundreds, etc. The existing `round()` uses ties-to-even.
- Follow the selected prose target: Small is plain and direct, Medium adds moderate context, and Large allows a fuller O/L-style setup in clear paragraphs. Do not omit givens or add filler to hit a target. Mathematical difficulty follows the approved split, never the wording profile.
- self_audit is internal provenance, not student text.
'''
    if feedback:
        system+='\n\nPREVIOUS VALIDATION FEEDBACK — FIX EVERY ITEM IN A FRESH BATCH:\n- '+'\n- '.join(feedback)
    mix=parse_mix(args.difficulty_mix)
    profile=args.question_description_length
    benchmark=spatial_tool().GRADE_BENCHMARKS[args.grade]
    system+=f"\nGrade {args.grade} text-only CDS maximum: {benchmark['max_text_cds']}. {benchmark['rule']}"
    user=(f'Description profile: {profile.title()}, targeting {description_target(profile)} English prose words. '
          f'Generate exactly {args.count} schema-valid English questions now: '
          f"exactly {mix['easy']} easy, {mix['medium']} medium and {mix['hard']} hard. "
          'Do not stop after one question. Do not use dummy, placeholder, TODO or filler text anywhere. '
          'For a multipart question use empty strings for top-level approach, final and check and use level "NA"; '
          'the real answers belong only inside its leaf parts. For a single-part question parts is an empty array.')
    return [{'role':'system','content':system+'\n\n# CONTEXT BUNDLE\n\n'+context},{'role':'user','content':user}]

def translation_terms(english,grade):
    spec=importlib.util.spec_from_file_location('qgen_author_terms',ROOT/'tools/check-si-terms.py')
    gate=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    terms=gate.load_dictionary(str(gate.DICT_PATH))['terms']
    matched=set()
    for q in english['questions']:
        for node in [q,*q['parts']]:
            for field in ('stem','text','approach','final'):
                if text:=node.get(field):
                    matched.update(gate.matched_english_terms(text,terms))
    selected={}
    for term in sorted(matched):
        for g,entry in terms[term]['grades'].items():
            if int(g)==grade:
                selected[term]={key:entry[key] for key in ('si','alt','format') if key in entry}
    return selected


def translation_messages(english,translation_context,grade):
    system='''Translate this complete English mathematics batch into natural formal Sri Lankan O/L textbook Sinhala. Preserve every number, variable, symbol, KaTeX fragment, part label, unit and mathematical dependency exactly. Units stay as English symbols after the number in Sinhala.

Rules:
- Copy every numeric string and its math delimiters exactly from the corresponding English field, including digit grouping, decimal zeros, signs and units. Copy `$2\\,524\\text{ m}$` verbatim; never rewrite it as `2,524 m` or localize its separators. Check each Sinhala field against its English partner before returning.
- Use a supplied grade-level dictionary rendering each time its English term appears in the source field; the alternatives are allowed inflections/renderings, and format entries describe the required notation.
- Use curriculum-standard mathematics terminology. Mathematical centre is මැද/මද්‍ය/කේන්ද්‍රය, never මධ්‍යස්ථානය.
- Translate contexts idiomatically, never word-for-word. Sports warm-up area is ව්‍යායාම ප්‍රදේශයක් or පෙරහුරු ප්‍රදේශයක්, never උණුසුම් වීමේ ප්‍රදේශයක්.
- Keep each question's distinctive stem structure in Sinhala. Compare the Sinhala stems across the batch and rephrase repeated openings and sentence templates without changing the givens or task.
- Preserve mathematical modifiers exactly: “single surd in simplest form” is සරලම තනි කරණියක් ලෙස.
- Exact mathematical value/type is normally නිවැරදි or තථ්‍ය, never ස්ථිර.
- Use standard textbook phrasing such as ලවයත් හරයත් and එම අගය. Avoid translationese, leading “...සඳහා,” calques, and spoken/colloquial forms.
- Preserve each approach's opening rule and its reason before calculation. Keep object and quantity names consistent and avoid redundant pronouns and repeated count nouns.
- Sinhala finals must answer the question directly. Prefer concise values or noun phrases with units where required, without trailing particles or redundant copulas.
- Keep one idea per paragraph, blank lines preserved, every computation on its own line, and Sinhala prose paragraphs short. Never put Sinhala inside \\text{}.
- Use plain paragraphs, not Markdown bullets or numbered lists. Keep minus signs and other arithmetic operators inside math delimiters.
- For multipart questions top-level approach_si/final_si are empty. For single-part questions parts is empty.
Return strict schema JSON only.'''
    system += '\n\n# QGEN TRANSLATION CONTEXT\n\n' + translation_context
    system += '\n\n# MATCHED GRADE DICTIONARY TERMS\n\n' + json.dumps(translation_terms(english,grade),ensure_ascii=False)
    return [{'role':'system','content':system},{'role':'user','content':'Translate this batch:\n```json\n'+json.dumps(english,ensure_ascii=False)+'\n```'}]


def merge_translation(english,tr):
    def required(value,field):
        if not isinstance(value,str) or not value.strip(): raise ValueError(f'{field}: empty Sinhala translation')
        return value

    out=copy.deepcopy(english)
    byn={q['n']:q for q in tr['questions']}
    if sorted(byn)!=sorted(q['n'] for q in out['questions']): raise ValueError('translation question ids mismatch')
    for q in out['questions']:
        t=byn[q['n']]
        q['stem_si']=required(t['stem_si'],f"Q{q['n']} stem_si")
        if q.get('parts'):
            tb={p['label']:p for p in t['parts']}
            if sorted(tb)!=sorted(p['label'] for p in q['parts']): raise ValueError(f"Q{q['n']}: translation part labels mismatch")
            for p in q['parts']:
                z=tb[p['label']]
                prefix=f"Q{q['n']}.{p['label']}"
                p['text_si']=required(z['text_si'],f'{prefix} text_si')
                p['approach_si']=required(z['approach_si'],f'{prefix} approach_si')
                p['final_si']=required(z['final_si'],f'{prefix} final_si')
        else:
            q['approach_si']=required(t['approach_si'],f"Q{q['n']} approach_si")
            q['final_si']=required(t['final_si'],f"Q{q['n']} final_si")
    return out


def repair_terms(content):
    repl=[
        ('උණුසුම් වීමේ ප්‍රදේශයක්','පෙරහුරු ප්‍රදේශයක්'),('උණුසුම් වීමේ ප්‍රදේශ','පෙරහුරු ප්‍රදේශ'),
        ('ලවය සහ හරය යන දෙකම','ලවයත් හරයත්'),('ලවයත් හරයත් යන දෙකම','ලවයත් හරයත්'),
        ('සංඛ්‍යාංකය සහ හරය','ලවයත් හරයත්'),('ස්ථිර දශම වර්ගය','තථ්‍ය දශම වර්ගය'),
        ('සරලම කරණි ආකාරයෙන් තනි කරණියක් ලෙස','සරලම තනි කරණියක් ලෙස'),
        ('ලැබෙන පිළිතුර පරිමේයද','එම අගය පරිමේය සංඛ්‍යාවක්ද'),
    ]
    changes=[]
    def rec(x,path):
        if isinstance(x,dict):
            for k,v in list(x.items()): x[k]=rec(v,path+[str(k)])
        elif isinstance(x,list):
            for i,v in enumerate(x): x[i]=rec(v,path+[str(i)])
        elif isinstance(x,str) and path and path[-1].endswith('_si'):
            old=x
            x=re.sub(r'වර්ග මීටර \$([^$]+)\$',lambda m:'$'+m.group(1)+r'\ \text{m}^2$',x)
            x=re.sub(r'(?<!වර්ග )මීටර \$([^$]+)\$',lambda m:'$'+m.group(1)+r'\ \text{m}$',x)
            x=re.sub(r'කිලෝග්‍රෑම් \$([^$]+)\$',lambda m:'$'+m.group(1)+r'\ \text{kg}$',x)
            for a,b in repl: x=x.replace(a,b)
            if path[-1]=='final_si' and x.strip() and not any('\u0d80'<=ch<='\u0dff' for ch in x): x=x.rstrip()+' වේ.'
            paras=[]
            for para in x.split('\n\n'):
                if len(para)>180 and not para.lstrip().startswith('$'):
                    cut=-1
                    for cue in ('එම නිසා','එබැවින්','අනතුරුව','එවිට'):
                        pos=para.find(cue,80)
                        if pos>60: cut=pos; break
                    if cut>0: para=para[:cut].rstrip(' ,;')+'.\n\n'+para[cut:]
                paras.append(para)
            x='\n\n'.join(paras)
            if x!=old: changes.append(('.'.join(path),old,x))
        return x
    rec(content,[])
    return changes


def content_doc(content,args):
    qs=[]
    for q in content['questions']:
        targets=q['diagram_targets']
        row={'n':q['n'],'difficulty':q['difficulty'],'lessons':[args.lesson_key],'signal_source_url':q['signal_source_url'],'signal_key':q['signal_key'],'stem':q['stem'],'stem_si':q['stem_si']}
        if q.get('parts'):
            row['parts']=[]
            for p in q['parts']:
                part={k:p[k] for k in ['label','text','text_si','approach','approach_si','final','final_si','check','level']}
                if p['label'] in targets:
                    part['requires_figure']=True
                row['parts'].append(part)
        else:
            for k in ['approach','approach_si','final','final_si','check','level']: row[k]=q[k]
        if 'stem' in targets:
            row['requires_figure']=True
        elif not targets or any(p['label'] not in targets for p in q['parts']):
            row['visual_note']=q['diagram_reason']
        qs.append(row)
    return {'id_seed':args.id_seed,'difficulty':args.batch_difficulty,'lessons':{args.lesson_key:args.lesson_id},'questions':qs}

def write_content(run,doc):
    text=yaml.safe_dump(doc,allow_unicode=True,sort_keys=False,width=1000)
    (run/'content.yaml').write_text(text,encoding='utf-8')

def term_gate(run,grade):
    r=subprocess.run(['python3',str(ROOT/'tools/check-si-terms.py'),str(run/'content.yaml'),'--grade',str(grade)],cwd=ROOT,text=True,capture_output=True)
    return r.returncode,(r.stdout+r.stderr).strip()

def content_gate(run,grade):
    r=subprocess.run(['python3',str(ROOT/'tools/check-content.py'),str(run/'content.yaml'),'--grade',str(grade),'--draft'],cwd=ROOT,text=True,capture_output=True)
    return r.returncode,(r.stdout+r.stderr).strip()

def draft_quality_gate(run,grade):
    tc,tout=term_gate(run,grade)
    cc,cout=content_gate(run,grade)
    parts=[]
    if tout: parts.append('CORPUS TERMINOLOGY GATE\n'+tout)
    if cout: parts.append('BILINGUAL CONTENT/QUANTITY GATE\n'+cout)
    return (tc or cc),'\n\n'.join(parts)

def staged_smoke(run):
    out=run/'llm-staged-smoke.json'
    r=subprocess.run(['python3',str(ROOT/'tools/build-staged.py'),str(run/'content.yaml'),'--out',str(out)],cwd=ROOT,text=True,capture_output=True)
    return r.returncode,(r.stdout+r.stderr).strip()

def parse_mix(spec):
    out={}
    for part in spec.split(','):
        k,v=part.strip().split('=',1); out[k.strip().lower()]=int(v)
    return out

def generate_validated(run,context,args,checker,usage):
    feedback=[]
    gen_path=run/'llm-generation.json'
    for attempt in range(1,args.max_generation_attempts+1):
        print(f'generation attempt {attempt}',flush=True)
        cand,u=call_gemini(run,generation_messages(context,args,feedback),f'llm_generation_{attempt}',GEN_SCHEMA)
        usage['gemini'].append({'stage':'generation','attempt':attempt,**u})
        save_json(run/'llm-usage.json',usage)
        cand=normalize(cand)
        save_json(gen_path,cand)
        errors=validate_generation(cand,args,checker,signal_map_from_context(context))
        (run/f'llm-generation-attempt-{attempt}-validation.log').write_text(('PASS: 0 generation validation errors\n' if not errors else '\n'.join(errors)+'\n'),encoding='utf-8')
        if not errors: return cand,[]
        feedback=errors
    return None,feedback

def parse_args(argv=None):
    ap=argparse.ArgumentParser()
    ap.add_argument('--run',required=True)
    ap.add_argument('--context')
    ap.add_argument('--grade',type=int,choices=range(6,12),required=True)
    ap.add_argument('--external-llms',type=str.lower,choices=['yes','no'],default='no')
    ap.add_argument('--question-description-length',type=str.lower,choices=DESCRIPTION_RANGES,default='small')
    ap.add_argument('--lesson-id',required=True)
    ap.add_argument('--count',type=int,required=True)
    ap.add_argument('--difficulty-mix',required=True)
    ap.add_argument('--batch-difficulty',type=str.lower,default='easy',choices=['easy','medium','hard'])
    ap.add_argument('--id-seed')
    ap.add_argument('--reuse-generation',action='store_true')
    ap.add_argument('--reuse-translation',action='store_true')
    ap.add_argument('--max-generation-attempts',type=int,choices=(1,2),default=2)
    return ap.parse_args(argv)

def main(argv=None):
    args=parse_args(argv)
    if args.external_llms != 'yes':
        print('llm-author: external drafting requires --external-llms yes after plan approval',file=sys.stderr)
        return 2
    run=Path(args.run); run.mkdir(parents=True,exist_ok=True)
    if not args.id_seed: args.id_seed='llm-'+time.strftime('%Y%m%d')+'-'+uuid.uuid4().hex[:8]
    context_path=Path(args.context) if args.context else run/'llm-context.md'
    context=context_path.read_text(encoding='utf-8')
    task_block=re.search(r'^## GENERATION TASK\n\n```json\n(.*?)\n```$',context,re.M|re.S)
    task=json.loads(task_block[1]) if task_block else {}
    args.lesson_key=task.get('lesson_key')
    if not args.lesson_key or task.get('lesson_id') != args.lesson_id:
        print('llm-author: rebuild the context with the approved --card KEY=NN and matching --lesson-id',file=sys.stderr)
        return 2
    translation_context_path=run/'llm-translation-context.md'
    translation_context=(translation_context_path.read_text(encoding='utf-8') if translation_context_path.exists() else '')
    translation_context+=f'\nPreserve the selected {args.question_description_length.title()} description profile in natural Sinhala, with equivalent detail, plain wording and no filler. Do not change mathematical difficulty.'
    checker=check_tool()
    usage_path=run/'llm-usage.json'
    usage=json.loads(usage_path.read_text(encoding='utf-8')) if usage_path.exists() else {}
    usage.setdefault('gemini',[])
    gen_path=run/'llm-generation.json'
    if args.reuse_generation and gen_path.exists():
        english=normalize(json.loads(gen_path.read_text(encoding='utf-8')))
    else:
        english,errors=generate_validated(run,context,args,checker,usage)
        if english is None:
            print('generation validation failed:',*errors,sep='\n- ')
            return 2
    errors=validate_generation(english,args,checker,signal_map_from_context(context))
    (run/'llm-generation-validation.log').write_text(('PASS: 0 generation validation errors\n' if not errors else '\n'.join(errors)+'\n'),encoding='utf-8')
    if errors:
        print('generation validation failed:',*errors,sep='\n- ')
        return 2
    diagram=[{k:q[k] for k in ('n','signal_id','diagram_candidate','diagram_reason','diagram_targets')} for q in english['questions']]
    save_json(run/'llm-diagram-candidates.json',diagram)

    tr_path=run/'llm-initial-sinhala.json'
    if args.reuse_translation and tr_path.exists():
        tr=json.loads(tr_path.read_text(encoding='utf-8'))
    else:
        tr,u=call_gemini(run,translation_messages(english,translation_context,args.grade),'llm_initial_sinhala',TRANSLATION_SCHEMA)
        usage['gemini'].append({'stage':'initial_translation',**u})
        save_json(usage_path,usage)
        save_json(tr_path,tr)
    content=merge_translation(english,tr)
    repair_terms(content)
    write_content(run,content_doc(content,args))
    code,out=draft_quality_gate(run,args.grade)
    (run/'llm-term-gate.log').write_text(out+'\n',encoding='utf-8')
    save_json(run/'llm-final-bilingual.json',content)
    pending=[f"Q{q['n']}" for q in diagram if q['diagram_candidate']]
    if pending:
        smoke,smokeout=0,'Draft pending required question/part VDD: '+', '.join(pending)
        print(smokeout+' — author figures and run the normal visual checks and diagram critic.')
    else:
        smoke,smokeout=staged_smoke(run)
    (run/'llm-staged-smoke.log').write_text(smokeout+'\n',encoding='utf-8')
    if smoke!=0:
        print('content.yaml failed build-staged smoke validation; see llm-staged-smoke.log')
        return 5
    if code!=0:
        print('terminology/content gate failed; correct locally before continuing, see llm-term-gate.log')
        return 4
    print('llm-author: ok — content.yaml written; ordinary qgen gates/critics still required')
    return 0

if __name__=='__main__':
    raise SystemExit(main())
