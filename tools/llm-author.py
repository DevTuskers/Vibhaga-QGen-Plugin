#!/usr/bin/env python3
"""External-LLM draft authoring for vibhaga-qgen.

SubQ drafts the English batch and initial Sinhala. Gemini performs a Sri Lankan
O/L linguistic audit/repair. The output is an untrusted content.yaml draft that
must still pass the ordinary qgen gates, independent critics, visual checks,
and flagged-only publish proofs.
"""
import argparse, copy, importlib.util, json, os, re, subprocess, sys, time, urllib.error, urllib.request, uuid
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from stem_quality import DESCRIPTION_RANGES, description_target

SUBQ_API = 'https://api.subq.ai/v1/chat/completions'
SUBQ_MODEL = 'subq-savant-1.4'
OPENROUTER_API = 'https://openrouter.ai/api/v1/chat/completions'
GEMINI_MODEL = 'google/gemini-3.8-flash'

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
        'required':['n','difficulty','signal_id','signal_source_url','signal_key','task_chain','stem','parts','diagram_candidate','diagram_reason','imperative_alignment','self_audit'],
        'properties':{
            'n':{'type':'integer'},
            'difficulty':{'type':'string','enum':['easy','medium','hard']},
            'signal_id':{'type':'string'}, 'signal_source_url':{'type':'string'}, 'signal_key':{'type':'string'},
            'task_chain':{'type':'string'}, 'stem':{'type':'string'},
            'parts':{'type':'array','items':PART},
            'approach':{'type':'string'}, 'final':{'type':'string'}, 'check':{'type':'string'},
            'level':{'type':'string'}, 'diagram_candidate':{'type':'boolean'}, 'diagram_reason':{'type':'string'},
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
AUDIT_SCHEMA = {
    'type':'object','additionalProperties':False,
    'required':['issues','english_stem_warnings','corrected_questions'],
    'properties':{
        'issues':{'type':'array','items':{
            'type':'object','additionalProperties':False,
            'required':['question','issue_category','current_sinhala','suggested_natural_textbook_sinhala','explanation'],
            'properties':{
                'question':{'type':'string'},'issue_category':{'type':'string'},
                'current_sinhala':{'type':'string'},'suggested_natural_textbook_sinhala':{'type':'string'},
                'explanation':{'type':'string'},
            }}},
        'english_stem_warnings':{'type':'array','items':{'type':'string'}},
        'corrected_questions':TRANSLATION_SCHEMA['properties']['questions'],
    },
}

def save_json(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

def usage_of(payload):
    u=payload.get('usage') or {}
    return {'prompt_tokens':u.get('prompt_tokens',0),'completion_tokens':u.get('completion_tokens',0),'total_tokens':u.get('total_tokens',0),'cost':payload.get('cost') or u.get('cost')}

def post_json(url,key,body,timeout=600):
    req=urllib.request.Request(url,data=json.dumps(body).encode(),headers={
        'Authorization':'Bearer '+key,'Content-Type':'application/json',
    },method='POST')
    try:
        with urllib.request.urlopen(req,timeout=timeout) as r: return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f'HTTP {e.code}: {e.read().decode("utf-8","replace")[:2000]}')

def call_subq(run,messages,schema_name,schema,max_tokens=50000,reasoning='max'):
    key=os.environ.get('SUBQ_API_KEY')
    if not key: raise SystemExit('SUBQ_API_KEY is not in the environment')
    payload=post_json(SUBQ_API,key,{
        'model':SUBQ_MODEL,'messages':messages,'reasoning_effort':reasoning,'max_tokens':max_tokens,
        'response_format':{'type':'json_schema','json_schema':{'name':schema_name,'strict':True,'schema':schema}},
    })
    save_json(run/f'{schema_name}-subq-response.json',payload)
    choice=payload['choices'][0]
    if choice.get('finish_reason')=='length': raise RuntimeError('SubQ response truncated at max_tokens')
    text=choice['message'].get('content')
    if not text: raise RuntimeError('SubQ returned no content')
    return json.loads(text),usage_of(payload)

def call_gemini(run,messages,schema_name,schema,max_tokens=50000,temperature=0.1):
    key=os.environ.get('OPENROUTER_API_KEY')
    if not key: raise SystemExit('OPENROUTER_API_KEY is not in the environment')
    req=urllib.request.Request(OPENROUTER_API,data=json.dumps({
        'model':GEMINI_MODEL,'messages':messages,'max_tokens':max_tokens,'temperature':temperature,
        'response_format':{'type':'json_schema','json_schema':{'name':schema_name,'strict':True,'schema':schema}},
    }).encode(),headers={
        'Authorization':'Bearer '+key,'Content-Type':'application/json',
        'HTTP-Referer':'https://app.devin.ai/','X-Title':'Vibhaga external LLM authoring',
    },method='POST')
    try:
        with urllib.request.urlopen(req,timeout=300) as r: payload=json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f'OpenRouter HTTP {e.code}: {e.read().decode("utf-8","replace")[:2000]}')
    save_json(run/f'{schema_name}-openrouter-response.json',payload)
    choice=payload['choices'][0]
    if choice.get('finish_reason')=='length': raise RuntimeError('Gemini response truncated')
    return json.loads(choice['message']['content']),usage_of(payload)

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
        if not q.get('diagram_reason') or not q.get('imperative_alignment'): errors.append(f'Q{n}: missing diagram reason or imperative alignment')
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
            if re.fullmatch(r'[0-9.\s()+\-*/%<>=!&|]+',expr) and not re.search(r'[+\-*/]',expr):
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
    system='''You are SubQ acting as a controlled draft writer inside vibhaga-qgen. The context bundle below is authoritative. Follow every qgen rule, especially scope-card exclusions, signal anchoring, accessible Sri Lankan contexts, bilingual-ready markdown, leaf-level checks, difficulty shape, exact mathematical logic, layout, and do-not-copy constraints.

You are drafting only; Devin will mechanically validate and independently criticise the result. Your output must be correct on the first pass. Use only writer-safe lesson sections supplied in the context. Do not use or mimic worked examples, exercises, activities, existing/live question chains, or facts not stated in the stem.

Additional pipeline rules:
- Every narrative task intent must be explicitly restated as an imperative/question and mapped 1-to-1 in imperative_alignment.
- Start every approach, including each part, with the relevant rule in prose and one short sentence linking it to the givens before calculation. Define new symbols and restate a shared rule briefly when reused. Include units and justify discrete bounds by checking a neighbour or giving an equivalent argument.
- Formula/geometry bridge equations are explicit first steps with units; never jump from a geometric given to prime factorisation.
- For exact-value/exact-decimal chains, each relevant approach starts by restating the exact inherited relationship before division, simplification, classification, or evaluation.
- Use exact mathematical qualifiers; never pair exact with “not a rounded answer”.
- Set diagram_candidate true only when a student-facing diagram materially helps; diagram output is advisory and does not itself create a figure.
- Copy signal_id, signal_source_url and signal_key exactly from the supplied SIGNAL KEY MAP for the chosen creative signal.
- Every check must be executable Python-style arithmetic/boolean logic accepted by tools/check-answers.py — never LaTeX, prose, or a truth assertion written as mathematics. Use `none — reason` only for pure classification/naming.
- For school rounding use `round_half_up(value, ndigits)`: ties round away from zero, and negative ndigits round to tens, hundreds, etc. The existing `round()` uses ties-to-even.
- Follow the selected prose target: Small is plain and direct, Medium adds moderate context, and Large allows a fuller O/L-style setup in clear paragraphs. Do not omit givens or add filler to hit a target. Mathematical difficulty follows the approved split, never the wording profile.
- self_audit is internal provenance, not student text.
'''
    if feedback:
        system+='\n\nPREVIOUS VALIDATION FEEDBACK — FIX EVERY ITEM IN A FRESH BATCH:\n- '+'\n- '.join(feedback)
    mix=parse_mix(args.difficulty_mix)
    profile=args.question_description_length
    user=(f'Description profile: {profile.title()}, targeting {description_target(profile)} English prose words. '
          f'Generate exactly {args.count} schema-valid English questions now: '
          f"exactly {mix['easy']} easy, {mix['medium']} medium and {mix['hard']} hard. "
          'Do not stop after one question. Do not use dummy, placeholder, TODO or filler text anywhere. '
          'For a multipart question use empty strings for top-level approach, final and check and use level "NA"; '
          'the real answers belong only inside its leaf parts. For a single-part question parts is an empty array.')
    return [{'role':'system','content':system+'\n\n# CONTEXT BUNDLE\n\n'+context},{'role':'user','content':user}]

def translation_messages(english,translation_context):
    system='''Translate this complete English mathematics batch into natural formal Sri Lankan O/L textbook Sinhala. Preserve every number, variable, symbol, KaTeX fragment, part label, unit and mathematical dependency exactly. Units stay as English symbols after the number in Sinhala.

Rules:
- Use curriculum-standard mathematics terminology. Mathematical centre is මැද/මද්‍ය/කේන්ද්‍රය, never මධ්‍යස්ථානය.
- Translate contexts idiomatically, never word-for-word. Sports warm-up area is ව්‍යායාම ප්‍රදේශයක් or පෙරහුරු ප්‍රදේශයක්, never උණුසුම් වීමේ ප්‍රදේශයක්.
- Preserve mathematical modifiers exactly: “single surd in simplest form” is සරලම තනි කරණියක් ලෙස.
- Exact mathematical value/type is normally නිවැරදි or තථ්‍ය, never ස්ථිර.
- Use standard textbook phrasing such as ලවයත් හරයත් and එම අගය. Avoid translationese, leading “...සඳහා,” calques, and spoken/colloquial forms.
- Preserve each approach's opening rule and its reason before calculation. Keep object and quantity names consistent and avoid redundant pronouns and repeated count nouns.
- Sinhala finals must answer the question directly. Prefer concise values or noun phrases with units where required, without trailing particles or redundant copulas.
- Keep one idea per paragraph, blank lines preserved, every computation on its own line, and Sinhala prose paragraphs short. Never put Sinhala inside \\text{}.
- For multipart questions top-level approach_si/final_si are empty. For single-part questions parts is empty.
Return strict schema JSON only.'''
    system += '\n\n# QGEN TRANSLATION CONTEXT\n\n' + translation_context
    return [{'role':'system','content':system},{'role':'user','content':'Translate this batch:\n```json\n'+json.dumps(english,ensure_ascii=False)+'\n```'}]

def translation_payload(content):
    out=[]
    for q in content['questions']:
        row={'n':q['n'],'stem_en':q['stem'],'stem_si':q.get('stem_si',''),'parts':[],'approach_en':q.get('approach',''),'approach_si':q.get('approach_si',''),'final_en':q.get('final',''),'final_si':q.get('final_si','')}
        for p in q.get('parts') or []:
            row['parts'].append({'label':p['label'],'text_en':p['text'],'text_si':p.get('text_si',''),'approach_en':p['approach'],'approach_si':p.get('approach_si',''),'final_en':p['final'],'final_si':p.get('final_si','')})
        out.append(row)
    return out

def audit_messages(content,translation_context,feedback=None):
    system='''You are Gemini acting as a dedicated Sinhala textbook linguistic critic for Sri Lankan G.C.E. O/L mathematics. Audit English source against Sinhala draft, then correct all Sinhala.

Audit for: critical omissions; grammar/case/postposition errors; noun/adjective mismatches; physical/spatial mistranslations; translationese and blind prepositional calques; awkward third-person constructions; cross-lingual semantic errors such as ස්ථිර for exact; question–answer predicate symmetry; adjacent root-word repetition; and Sri Lankan O/L textbook connectors.

Required style examples:
- “single surd in simplest form” → සරලම තනි කරණියක් ලෙස
- exact mathematical value/type → නිවැරදි / තථ්‍ය, never ස්ථිර
- ලවයත් හරයත්, not ලවය සහ හරය යන දෙකම
- prefer එම අගය over conversational ලැබෙන පිළිතුර
- stiff colon splices become natural connectors such as “සූත්‍රය භාවිතයෙන් පහත පරිදි සුළු කළ හැකිය:”
- mathematical centre is මැද/මද්‍ය/කේන්ද්‍රය, never මධ්‍යස්ථානය

Before correcting, cross-check the English source. If the English stem is ambiguous, logically inconsistent, or missing an explicit imperative restatement, or the English approach lacks the opening rule or its reason, report it in english_stem_warnings instead of masking it. Also report missing exact-chain or formula/geometry bridges. Empty array if none.

Corrected output rules: preserve every mathematical value, variable, KaTeX fragment, unit and part label exactly; units stay English symbols; never put Sinhala in \text{}; keep every paragraph short; return corrected_questions for every row even if unchanged. Use natural concise Sinhala in final_si when words are needed; preserve a maths-only final when it already answers the question.'''+('\n\n# QGEN TRANSLATION CONTEXT\n\n'+translation_context)
    if feedback:
        system+='\n\nMECHANICAL CORPUS-TERM GATE FEEDBACK — FIX EVERY VIOLATION EXACTLY:\n```text\n'+feedback[:12000]+'\n```'
    return [{'role':'system','content':system},{'role':'user','content':'Audit and correct this bilingual batch:\n```json\n'+json.dumps(translation_payload(content),ensure_ascii=False)+'\n```'}]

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

def apply_corrected(content,corrected_questions):
    return merge_translation(content,{'questions':corrected_questions})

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

def write_audit(run,audit):
    def cell(x): return str(x).replace('|','\\|').replace('\n','<br>')
    lines=['# Gemini Sinhala linguistic audit','','| Question | Issue Category | Current Sinhala | Suggested Natural Textbook Sinhala | Explanation |','|---|---|---|---|---|']
    if audit['issues']:
        for x in audit['issues']:
            lines.append('| '+' | '.join(cell(x[k]) for k in ['question','issue_category','current_sinhala','suggested_natural_textbook_sinhala','explanation'])+' |')
    else: lines.append('| — | No issues found | — | — | — |')
    lines.extend(['','## Upstream English stem warnings',''])
    lines.extend(('- '+cell(x) for x in audit.get('english_stem_warnings') or []) or ['None.'])
    (run/'llm-gemini-audit.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')

def content_doc(content,args):
    qs=[]
    for q in content['questions']:
        row={'n':q['n'],'difficulty':q['difficulty'],'lessons':['L01'],'signal_source_url':q['signal_source_url'],'signal_key':q['signal_key'],'stem':q['stem'],'stem_si':q['stem_si']}
        if q.get('parts'):
            row['parts']=[]
            for p in q['parts']:
                row['parts'].append({k:p[k] for k in ['label','text','text_si','approach','approach_si','final','final_si','check','level']})
        else:
            for k in ['approach','approach_si','final','final_si','check','level']: row[k]=q[k]
        qs.append(row)
    return {'id_seed':args.id_seed,'difficulty':args.batch_difficulty,'lessons':{'L01':args.lesson_id},'questions':qs}

def write_content(run,doc):
    text=yaml.safe_dump(doc,allow_unicode=True,sort_keys=False,width=1000)
    (run/'content.yaml').write_text(text,encoding='utf-8')

def term_gate(run,grade):
    r=subprocess.run(['python3',str(ROOT/'tools/check-si-terms.py'),str(run/'content.yaml'),'--grade',str(grade)],cwd=ROOT,text=True,capture_output=True)
    return r.returncode,(r.stdout+r.stderr).strip()

def content_gate(run,grade):
    r=subprocess.run(['python3',str(ROOT/'tools/check-content.py'),str(run/'content.yaml'),'--grade',str(grade)],cwd=ROOT,text=True,capture_output=True)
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

def generate_validated(run,context,args,checker,usage,initial_feedback=None,stage='generation'):
    feedback=initial_feedback or []
    gen_path=run/'llm-generation.json'
    for attempt in range(1,args.max_generation_attempts+1):
        print(f'{stage} attempt {attempt}',flush=True)
        cand,u=call_subq(run,generation_messages(context,args,feedback),'llm_generation',GEN_SCHEMA,reasoning=args.subq_reasoning)
        usage['subq'].append({'stage':stage,'attempt':attempt,**u})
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
    ap.add_argument('--reuse-audit',action='store_true',help='reuse llm-gemini-audit.json when iterating tooling; never for a fresh content batch')
    ap.add_argument('--max-generation-attempts',type=int,default=2)
    ap.add_argument('--subq-reasoning',default='high',choices=['low','medium','high','max'],help='SubQ reasoning effort for English generation; translation stays high')
    ap.add_argument('--max-upstream-regenerations',type=int,default=1,help='automatic English+Sinhala regeneration rounds after Gemini upstream stem warnings')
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
    translation_context_path=run/'llm-translation-context.md'
    translation_context=(translation_context_path.read_text(encoding='utf-8') if translation_context_path.exists() else '')
    translation_context+=f'\nPreserve the selected {args.question_description_length.title()} description profile in natural Sinhala, with equivalent detail, plain wording and no filler. Do not change mathematical difficulty.'
    checker=check_tool()
    usage={'subq':[],'gemini':[]}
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
    diagram=[{'n':q['n'],'diagram_candidate':q['diagram_candidate'],'diagram_reason':q['diagram_reason']} for q in english['questions']]
    save_json(run/'llm-diagram-candidates.json',diagram)

    tr_path=run/'llm-initial-sinhala.json'
    if args.reuse_translation and tr_path.exists():
        tr=json.loads(tr_path.read_text(encoding='utf-8'))
    else:
        tr,u=call_subq(run,translation_messages(english,translation_context),'llm_initial_sinhala',TRANSLATION_SCHEMA,reasoning='high')
        usage['subq'].append({'stage':'initial_translation',**u})
        save_json(tr_path,tr)
    content=merge_translation(english,tr)
    repair_terms(content)

    audit_path=run/'llm-gemini-audit.json'
    if args.reuse_audit and audit_path.exists():
        audit=json.loads(audit_path.read_text(encoding='utf-8'))
        write_audit(run,audit)
    else:
        audit,u=call_gemini(run,audit_messages(content,translation_context),'llm_gemini_audit',AUDIT_SCHEMA)
        usage['gemini'].append({'stage':'linguistic_audit',**u})
        write_audit(run,audit)
        save_json(audit_path,audit)
    upstream_round=0
    while audit.get('english_stem_warnings') and upstream_round < args.max_upstream_regenerations:
        warnings=audit['english_stem_warnings']
        save_json(run/'llm-english-stem-warnings.json',warnings)
        upstream_round+=1
        print(f'Gemini found upstream English stem warnings; automatic regeneration round {upstream_round}:')
        print('\n'.join('- '+x for x in warnings))
        regen_feedback=['Gemini upstream English warning — eliminate this root cause in the English source: '+x for x in warnings]
        english,errors=generate_validated(run,context,args,checker,usage,regen_feedback,'upstream_regeneration')
        if english is None:
            print('upstream regeneration validation failed:',*errors,sep='\n- ')
            return 2
        errors=validate_generation(english,args,checker,signal_map_from_context(context))
        (run/'llm-generation-validation.log').write_text(('PASS: 0 generation validation errors\n' if not errors else '\n'.join(errors)+'\n'),encoding='utf-8')
        if errors:
            print('upstream regeneration validation failed:',*errors,sep='\n- ')
            return 2
        diagram=[{'n':q['n'],'diagram_candidate':q['diagram_candidate'],'diagram_reason':q['diagram_reason']} for q in english['questions']]
        save_json(run/'llm-diagram-candidates.json',diagram)
        tr,u=call_subq(run,translation_messages(english,translation_context),'llm_initial_sinhala',TRANSLATION_SCHEMA,reasoning='high')
        usage['subq'].append({'stage':'upstream_initial_translation','round':upstream_round,**u})
        save_json(tr_path,tr)
        content=merge_translation(english,tr)
        repair_terms(content)
        audit,u=call_gemini(run,audit_messages(content,translation_context),'llm_gemini_audit',AUDIT_SCHEMA)
        usage['gemini'].append({'stage':'upstream_linguistic_audit','round':upstream_round,**u})
        write_audit(run,audit)
        save_json(run/'llm-gemini-audit.json',audit)
    if audit.get('english_stem_warnings'):
        save_json(run/'llm-english-stem-warnings.json',audit['english_stem_warnings'])
        print('Gemini still reports upstream English stem warnings after automatic regeneration:')
        print('\n'.join('- '+x for x in audit['english_stem_warnings']))
        return 3
    content=apply_corrected(content,audit['corrected_questions'])
    repair_terms(content)
    write_content(run,content_doc(content,args))
    code,out=draft_quality_gate(run,args.grade)
    (run/'llm-term-gate.log').write_text(out+'\n',encoding='utf-8')
    for attempt in range(1,3):
        if code==0: break
        print(f'terminology repair pass {attempt}',flush=True)
        audit2,u=call_gemini(run,audit_messages(content,translation_context,out),'llm_gemini_term_repair',AUDIT_SCHEMA)
        usage['gemini'].append({'stage':'terminology_repair','attempt':attempt,**u})
        content=apply_corrected(content,audit2['corrected_questions'])
        repair_terms(content)
        write_content(run,content_doc(content,args))
        code,out=draft_quality_gate(run,args.grade)
        (run/'llm-term-gate.log').write_text(out+'\n',encoding='utf-8')
    save_json(run/'llm-final-bilingual.json',content)
    smoke,smokeout=staged_smoke(run)
    (run/'llm-staged-smoke.log').write_text(smokeout+'\n',encoding='utf-8')
    save_json(run/'llm-usage.json',usage)
    if smoke!=0:
        print('content.yaml failed build-staged smoke validation; see llm-staged-smoke.log')
        return 5
    if code!=0:
        print('terminology/content gate still failing after Gemini repairs; see llm-term-gate.log')
        return 4
    print('llm-author: ok — content.yaml written; ordinary qgen gates/critics still required')
    return 0

if __name__=='__main__':
    raise SystemExit(main())
