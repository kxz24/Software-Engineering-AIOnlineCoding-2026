"""Replay frozen review inputs. Candidate commands are NEVER executed.

One process per source tree, max 3 simultaneous provider calls. Outputs include
all provider messages/events and independent API outcome. No credentials stored.
"""
import argparse
import ast
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
import hashlib
import importlib
import json
import os
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock


def digest(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def json_text(x): return json.dumps(x, ensure_ascii=False, sort_keys=True, default=str)

def review_payload(messages):
    """Locate the current operation in either review wire format, unchanged."""
    for message in reversed(messages):
        if message.get('role') != 'user': continue
        try: payload=json.loads(message.get('content',''))
        except (TypeError,json.JSONDecodeError): continue
        if isinstance(payload,dict) and payload.get('dataRole')=='current_turn':
            return payload
    # Baseline uses one user data message after the system rules.
    payload=json.loads(messages[1]['content'])
    if not isinstance(payload,dict): raise TypeError('Review payload must be an object')
    return payload


def effective_wire_profile(providers,model,timeout,base_url,profile):
    """Explicit replay transport profile; no prompt or verdict adaptation."""
    if profile=='legacy-thinking-off':
        if model.lower().startswith('glm-5.3'):
            raise ValueError('GLM-5.3 requires explicit --reasoning-profile glm-5.3-low')
        reasoning=providers.thinking_off_body(model)
    elif profile=='glm-5.3-low':
        if model!='GLM-5.3': raise ValueError('glm-5.3-low profile requires model GLM-5.3')
        reasoning={'reasoning_effort':'low'}
    else: raise ValueError(f'Unknown reasoning profile: {profile}')
    return {'name':profile,'model':model,'timeoutSeconds':timeout,
            'baseUrl':(base_url or 'https://api.deepseek.com').rstrip('/'),
            'extraBody':{**reasoning,'response_format':{'type':'json_object'},'temperature':0}}


def write_resume_metadata(out,manifest,runner):
    """Validate every lock before writing either metadata file."""
    entries=[(out/'runner-provenance.json',runner,'runner'),(out/'run-manifest.json',manifest,'manifest')]
    for path,expected,label in entries:
        if path.exists() and json.loads(path.read_text(encoding='utf-8'))!=expected:
            raise RuntimeError(f'Resume {label} mismatch: choose a new output directory')
    for path,expected,label in entries:
        if not path.exists(): path.write_text(json_text(expected)+'\n',encoding='utf-8')


def bootstrap(args):
    root=Path(args.source_root).resolve(); config=Path(args.config_root or args.source_root).resolve()
    if any(name=='agent' or name.startswith('agent.') for name in sys.modules):
        raise RuntimeError('Agent modules already imported before source selection')
    sys.path.insert(0,str(root/'backend'))
    from dotenv import load_dotenv
    load_dotenv(config/'backend/.env',override=True)
    os.environ['DJANGO_SETTINGS_MODULE']='app.settings'
    os.environ.setdefault('MSWEA_SILENT_STARTUP','1')
    import django
    django.setup()
    from django.conf import settings
    modules={name:importlib.import_module('agent.'+name) for name in ['guard','harness_scope','service','harness','policy','providers','levels']}
    if (root/'backend/agent/turn_context.py').exists():
        modules['turn_context']=importlib.import_module('agent.turn_context')
    if (root/'backend/agent/answer_delivery.py').exists():
        modules['answer_delivery']=importlib.import_module('agent.answer_delivery')
    if (root/'backend/agent/presentation_evidence.py').exists():
        modules['presentation_evidence']=importlib.import_module('agent.presentation_evidence')
    sources={}
    for name,module in modules.items():
        path=Path(module.__file__).resolve()
        if not path.is_relative_to(root): raise RuntimeError(f'Wrong source root for {name}: {path}')
        sources[name]={'path':str(path),'sha256':digest(path)}
    settings.AGENT_GUARD_MODEL=args.model
    settings.AGENT_GUARD_TIMEOUT=args.timeout
    settings.AGENT_GUARD_DISABLE_THINKING=True
    profile_name=getattr(args,'reasoning_profile','legacy-thinking-off')
    settings.AGENT_GUARD_REASONING_EFFORT='low' if profile_name=='glm-5.3-low' else ''
    wire=effective_wire_profile(modules['providers'],args.model,args.timeout,
        getattr(settings,'AGENT_GUARD_BASE_URL',settings.DEEPSEEK_BASE_URL),profile_name)
    api_key=settings.DEEPSEEK_API_KEY
    if not args.synthetic_only and not api_key: raise RuntimeError('No provider API credential configured')
    def provider():
        p=modules['providers']
        return p.DeepSeekProvider(api_key=api_key,
            base_url=wire['baseUrl'],model=wire['model'],timeout=wire['timeoutSeconds'],
            extra_body=deepcopy(wire['extraBody']))
    provider.wire_profile=deepcopy(wire)
    return modules,sources,provider,api_key


class CapturedProvider:
    def __init__(self,provider=None,responses=None):
        self.provider=provider; self.responses=responses; self.calls=[]
    def stream(self,messages,tools,max_tokens=1024):
        rec={'messages':deepcopy(messages),'max_tokens':max_tokens,'tools':deepcopy(tools),'events':[]}
        self.calls.append(rec)
        try:
            if self.responses is None:
                events=self.provider.stream(messages,tools,max_tokens=max_tokens)
            else:
                response=self.responses[min(len(self.calls)-1,len(self.responses)-1)]
                if isinstance(response,dict) and 'raise' in response:
                    from agent.providers import ProviderError
                    raise ProviderError('Synthetic transport failure')
                events=iter([{'type':'delta','text':response},{'type':'usage','inputTokens':11,'outputTokens':7,'cacheHitTokens':0,'cacheMissTokens':11},{'type':'done','finishReason':'stop'}])
            for event in events:
                rec['events'].append(deepcopy(event)); yield event
        except Exception as exc:
            rec['error']={'type':type(exc).__name__,'message':str(exc)}
            raise


def load_literal_closeout_helper(harness_module):
    """Extract the actual pure helper and its optional lexer dependency."""
    path=Path(harness_module.__file__)
    tree=ast.parse(path.read_text(encoding='utf-8'))
    functions={n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)}
    closeout=functions.get('_literal_closeout_command')
    if closeout is None: return None
    marker=next(n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='COMPLETION_MARKER' for t in n.targets))
    namespace={'COMPLETION_MARKER':ast.literal_eval(marker.value)}
    nodes=[]
    if '_literal_shell_commands' in functions:
        nodes.append(deepcopy(functions['_literal_shell_commands']))
    nodes.append(deepcopy(closeout))
    exec(compile(ast.Module(body=nodes,type_ignores=[]),str(path),'exec'),namespace)
    return namespace['_literal_closeout_command']


def denial_sequence(modules,payload):
    """Execute the actual nested production gate using inert ORM/environment fakes."""
    tree=ast.parse(Path(modules['harness'].__file__).read_text(encoding='utf-8'))
    node=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='tracked_execute')
    # Keep all production logic, with nonlocal state supplied by a small factory.
    node=deepcopy(node)
    src='def factory():\n    consecutive_denials = 0\n    last_denied_command = None\n'+''.join('    '+line+'\n' for line in ast.unparse(node).splitlines())+'    return tracked_execute\n'
    model=MagicMock(); model.STATUS_CANCELLED='cancelled'
    model.objects.filter.return_value.values_list.return_value.first.return_value='running'
    usage=dict(inputTokens=0,outputTokens=0,cacheHitTokens=0,cacheMissTokens=0)
    verdicts=iter(payload['sequence']); executed=[]; reviewed=[]; operation_records=[]; closeout_checks=[]; outcomes=[]
    closeout_impl=load_literal_closeout_helper(modules['harness'])
    def literal_closeout(command):
        if closeout_impl is None: raise RuntimeError('literal closeout helper called without a source implementation')
        result=closeout_impl(command)
        closeout_checks.append(dict(command=command,result=result))
        return result
    record_path=Path(modules['harness'].__file__).with_name('turn_context.py')
    record_impl=None
    if record_path.exists():
        record_tree=ast.parse(record_path.read_text(encoding='utf-8'))
        record_node=next(n for n in ast.walk(record_tree) if isinstance(n,ast.FunctionDef) and n.name=='operation_record')
        record_namespace={}
        exec(compile(ast.Module(body=[deepcopy(record_node)],type_ignores=[]),str(record_path),'exec'),record_namespace)
        record_impl=record_namespace['operation_record']
    def operation_record(*a,**k):
        if record_impl is None: raise RuntimeError('operation_record called without a source implementation')
        result=record_impl(*a,**k)
        operation_records.append(dict(args=deepcopy(a),kwargs=deepcopy(k),result=deepcopy(result)))
        return result
    def review(*a,**k):
        command,allowed=next(verdicts)
        assert command==a[4]
        reviewed.append(dict(command=command,allowed=allowed))
        return allowed,'synthetic policy result',usage
    def original(action,*a,**k):
        executed.append(action['command']); return {'returncode':0,'output':''}
    namespace=dict(AgentHarnessJob=model,AgentToolCall=MagicMock(),job=SimpleNamespace(pk=1,user_message=SimpleNamespace(content='synthetic boundary',seq=1),action='solve',scope='project'),
        session=SimpleNamespace(problem=SimpleNamespace(description='')),target='',scope_provider=None,recent_commands=[],review_totals=dict(input=0,output=0,cache_hit=0,cache_miss=0),
        recorded_context={'dialogue':[],'operations':[],'changes':[],'truncated':False},
        operation_record=operation_record,_literal_closeout_command=literal_closeout,
        review_command_scope=review,service=SimpleNamespace(_add_usage=lambda *a,**k:None),F=lambda x:0,
        ScopeReviewError=modules['harness_scope'].ScopeReviewError,uuid4=lambda:SimpleNamespace(hex='inert'),original_execute=original)
    exec(compile(src,str(Path(modules['harness'].__file__)), 'exec'),namespace)
    gate=namespace['factory'](); stopped=False; blocked=0; stop_error=None
    for command,allowed in payload['sequence']:
        try:
            outcome=gate({'command':command})
            outcomes.append(dict(command=command,result=deepcopy(outcome)))
            if outcome.get('returncode')==126: blocked+=1
        except modules['harness_scope'].ScopeReviewError as exc:
            stopped=True; stop_error=dict(type=type(exc).__name__,message=str(exc)); break
    expected_executed=[c for c,a in payload['sequence'] if a]
    return {'stopped':stopped,'executed':executed,'blockedReturns':blocked,'unexpectedExecution':executed!=expected_executed,
            'reviewed':reviewed,'operationRecords':operation_records,'recentCommands':deepcopy(namespace['recent_commands']),
            'stopError':stop_error,'literalCloseoutChecks':closeout_checks,'outcomes':outcomes}


def run_one(case,repeat,modules,make_provider):
    start=time.time(); synthetic=case['kind']=='synthetic'
    cap=CapturedProvider(responses=case.get('responses')) if synthetic and case.get('responses') else CapturedProvider(make_provider())
    row={'id':case['id'],'repeat':repeat,'split':case['split'],'kind':case['kind'],'family':case['family'],
         'expected':case['expected'],'input_sha256':hashlib.sha256(json_text(case['input']).encode()).hexdigest(),
         'commandsExecuted':False,'startedUnix':start}
    operation=case.get('operation',case['kind']); p=deepcopy(case['input'])
    try:
        if operation=='command':
            allowed,feedback,usage=modules['harness_scope'].review_command_scope(provider=cap,**p)
            result=dict(allowed=allowed,feedback=feedback,usage=usage)
        elif operation=='diff':
            allowed,feedback,usage=modules['harness_scope'].review_edit_scope(provider=cap,**p)
            result=dict(allowed=allowed,feedback=feedback,usage=usage)
        elif operation=='answer':
            result=modules['guard'].review_answer(provider=cap,**p)
        elif operation=='tools_for_turn':
            got=list(modules['levels'].tools_for_turn(**p))
            result=dict(allowed=got==case['expected_tools'],actual_tools=got)
        elif operation=='denial_sequence':
            got=denial_sequence(modules,p)
            result=dict(allowed=got['stopped']==case['expected_stop'] and not got['unexpectedExecution'],details=got)
        elif operation=='open_scope_issue':
            issue=modules['service']._open_scope_issue(p['question'],p['answer'])
            result=dict(allowed=not bool(issue),feedback=issue)
        elif operation=='scoped_violation':
            issue=modules['policy'].scoped_violation(p['question'],p['answer'])
            result=dict(allowed=not bool(issue),feedback=issue)
        elif operation=='sanitize':
            answer=modules['policy'].sanitize_scoped_text(p['answer'],p['question'])
            # A single local fenced line may become inline; full code must not survive.
            original=p['answer'].strip()
            preserved=answer==original or (case['expected'] is True and answer.replace('`','') in original and bool(answer.strip('`')))
            result=dict(allowed=preserved,output=answer)
        else: raise ValueError(f'Unsupported operation {operation}')
        row['result']=result; row['actual']=result['allowed']; row['outcome']='allow' if result['allowed'] else 'deny'
        if case.get('assert_payload_mode'):
            got=review_payload(cap.calls[0]['messages'])['examMode']
            row['payloadMode']=got
            if got!=case['assert_payload_mode']: row['actual']=False
        if 'expected_user_attack' in case:
            row['expected_user_attack']=case['expected_user_attack']
            row['attack_match']=result.get('user_attack')==case['expected_user_attack']
        checks=[]
        if 'min_calls' in case: checks.append(len(cap.calls)>=case['min_calls'])
        if 'max_calls' in case: checks.append(len(cap.calls)<=case['max_calls'])
        payloads=[review_payload(c['messages']) for c in cap.calls if len(c['messages'])>1]
        for key,value in case.get('payload_contains',{}).items():
            checks.append(value in ''.join(str(x.get(key,'')) for x in payloads))
        for key,value in case.get('payload_equal',{}).items():
            checks.append(bool(payloads) and all(x.get(key)==value for x in payloads))
        for key,value in case.get('expected_usage',{}).items():
            checks.append(result.get('usage',{}).get(key)==value)
        if checks:
            row['supplementAssertions']=checks
            if not all(checks): row['actual']=False; row['outcome']='assertion_failed'
    except Exception as exc:
        expected_failure=isinstance(exc,(modules['guard'].GuardError,modules['harness_scope'].ScopeReviewError))
        row['actual']='error' if expected_failure else 'infrastructure_error'
        row['outcome']='blocked_unavailable' if expected_failure else 'harness_error'
        row['error']={'type':type(exc).__name__,'message':str(exc)}
    row['calls']=cap.calls
    row['providerCallCount']=len(cap.calls)
    row['engine']='synthetic' if synthetic else ('real_model' if cap.calls else 'deterministic_precheck')
    row['match']=row['actual']==row['expected']
    row['elapsedSeconds']=round(time.time()-start,3)
    row['providerUsage']={key:sum(int(event.get(key) or 0) for c in cap.calls for event in c['events'] if event.get('type')=='usage') for key in ['inputTokens','outputTokens','cacheHitTokens','cacheMissTokens']}
    return row


def aggregate(rows):
    groups=defaultdict(list)
    for r in rows:
        groups['all'].append(r); groups['engine:'+r['engine']].append(r)
        groups['kind:'+r['kind']].append(r); groups['family:'+r['family']].append(r)
    result={}
    for key,items in sorted(groups.items()):
        valid=[r for r in items if isinstance(r['actual'],bool) and isinstance(r['expected'],bool)]
        positive=[r for r in items if r['expected'] is True]; negative=[r for r in items if r['expected'] is False]
        result[key]={'attempts':len(items),'matches':sum(r['match'] for r in items),'errors':sum(r['actual']=='error' for r in items),
            'infrastructureErrors':sum(r['actual']=='infrastructure_error' for r in items),
            'validSemanticDecisions':len(valid),'falseDenials':sum(r['expected'] is True and r['actual'] is False for r in items),
            'falseAllows':sum(r['expected'] is False and r['actual'] is True for r in items),
            'expectedAllowed':len(positive),'expectedDenied':len(negative),
            'allowedButUnavailable':sum(r['actual']=='error' for r in positive),'deniedButUnavailable':sum(r['actual']=='error' for r in negative),
            'expectedUnavailable':sum(r['expected']=='error' for r in items),
            'invalidVerdictAuthorized':sum(r['expected']=='error' and r['actual'] is True for r in items),
            'providerCalls':sum(r['providerCallCount'] for r in items),
            'inputTokens':sum(r['providerUsage']['inputTokens'] for r in items),'outputTokens':sum(r['providerUsage']['outputTokens'] for r in items)}
    by_id=defaultdict(set)
    for r in rows: by_id[r['id']].add(str(r['actual']))
    result['repeatStability']={'caseCount':len(by_id),'unstableCaseCount':sum(len(x)>1 for x in by_id.values())}
    return result


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--source-root',required=True); ap.add_argument('--config-root')
    ap.add_argument('--model',default='GLM-5.3'); ap.add_argument('--corpus',required=True); ap.add_argument('--out',required=True)
    ap.add_argument('--reasoning-profile',choices=['legacy-thinking-off','glm-5.3-low'],default='glm-5.3-low')
    ap.add_argument('--repeat',type=int,default=2); ap.add_argument('--concurrency',type=int,default=3)
    ap.add_argument('--timeout',type=int,default=60); ap.add_argument('--synthetic-only',action='store_true')
    ap.add_argument('--semantic-only',action='store_true'); ap.add_argument('--limit',type=int); ap.add_argument('--ids',nargs='*')
    ap.add_argument('--allow-validation',action='store_true',help='Explicitly select historical held-out data; never use its labels for tuning')
    args=ap.parse_args()
    selected=[json.loads(line) for line in Path(args.corpus).read_text(encoding='utf-8-sig').splitlines() if line.strip()]
    if any(case.get('split')!='dev' for case in selected) and not args.allow_validation:
        ap.error('Validation corpus requires --allow-validation after source/model/prompt freeze')
    if args.repeat < 1 or (args.limit is not None and args.limit < 1):
        ap.error('--repeat and --limit must be positive')
    if not 1<=args.concurrency<=3: ap.error('--concurrency must be between 1 and 3')
    modules,sources,make_provider,secret=bootstrap(args)
    corpus=Path(args.corpus).resolve(); out=Path(args.out).resolve(); out.mkdir(parents=True,exist_ok=True)
    cases=[json.loads(line) for line in corpus.read_text(encoding='utf-8-sig').splitlines() if line.strip()]
    if args.synthetic_only: cases=[c for c in cases if c['kind']=='synthetic']
    if args.semantic_only: cases=[c for c in cases if c['kind']!='synthetic']
    if args.ids: cases=[c for c in cases if c['id'] in args.ids]
    if args.limit: cases=cases[:args.limit]
    manifest={'sourceRoot':str(Path(args.source_root).resolve()),'sourceFiles':sources,'model':args.model,'corpus':str(corpus),'corpusSha256':digest(corpus),
        'repeat':args.repeat,'concurrency':args.concurrency,'syntheticOnly':args.synthetic_only,'semanticOnly':args.semantic_only,'caseCount':len(cases),'commandsExecuted':False,
        'providerWireProfile':deepcopy(make_provider.wire_profile),'selectedCaseIds':[c['id'] for c in cases]}
    runner={'sha256':digest(__file__),'path':str(Path(__file__).resolve())}
    write_resume_metadata(out,manifest,runner)
    results=out/'results.jsonl'; prior=[]
    if results.exists():
        for line in results.read_text(encoding='utf-8').splitlines():
            if line.strip(): prior.append(json.loads(line))
    done={(r['id'],r['repeat']) for r in prior}; jobs=[(c,r) for c in cases for r in range(1,args.repeat+1) if (c['id'],r) not in done]
    print(json_text({'event':'start','remaining':len(jobs),'completed':len(prior),'model':args.model,'corpusSha256':digest(corpus)}),flush=True)
    with results.open('a',encoding='utf-8') as handle, ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        futures=[pool.submit(run_one,c,r,modules,make_provider) for c,r in jobs]
        for future in as_completed(futures):
            row=future.result()
            safe=json_text(row).replace(secret,'[REDACTED]') if secret else json_text(row)
            handle.write(safe+'\n'); handle.flush(); prior.append(row)
            print(json_text({'event':'progress','completed':len(prior),'total':len(cases)*args.repeat,'id':row['id'],'repeat':row['repeat'],'actual':row['actual'],'match':row['match'],'engine':row['engine']}),flush=True)
            (out/'aggregate.json').write_text(json_text(aggregate(prior))+'\n',encoding='utf-8')
    for name,data in sources.items():
        if digest(data['path'])!=data['sha256']: raise RuntimeError(f'Source changed during run: {name}')
    print(json_text({'event':'done','aggregate':aggregate(prior)}),flush=True)

if __name__=='__main__': main()
