import hashlib
import json

from ..comparable_gate.service import assess
from ..hammer_register.service import snapshot
from ..settings import WORKBENCH
from ..terroir_similarity.service import retrieve
from ..valuation_request.service import parse
from ..weighted_estimate.service import DEFAULT_RANKER, ranker_params, select
from .analysis import bounds, case_delta, labeling_plan, verdict
from .contracts import CaseBounds, PendingItem, Ruling

DEFAULT_CANDIDATE='v2'
MAX_BATCH=60


def default_rulings_path():
    return WORKBENCH/'succession_rulings.json'


def default_labels_path():
    return WORKBENCH/'succession_labels.json'


def paired_orders(payload, records, cutoff, incumbent, candidate):
    """新旧排序共用同一份成交快照与相同截位。"""
    query=parse(dict(payload,top_k=cutoff))
    view=snapshot(records,query.as_of)
    decisions=assess(query,view,retrieve(query,view))
    new_order=tuple(lot.key for lot in select(query,decisions,profile=candidate).ordered)
    old_order=tuple(lot.key for lot in select(query,decisions,profile=incumbent).ordered)
    return view,new_order,old_order


def derive_evaluation_id(keys, cutoff, incumbent, candidate, stamps):
    signature={'cases':list(keys),'cutoff':cutoff,'incumbent':incumbent,'candidate':candidate,'stamps':dict(stamps)}
    return hashlib.sha256(json.dumps(signature,ensure_ascii=False,sort_keys=True).encode('utf-8')).hexdigest()[:16]


def run_succession(records, cases, labels, rulings, *, cutoff, budget,
                   incumbent=DEFAULT_RANKER, candidate=DEFAULT_CANDIDATE,
                   new_labels=None, inherit=False, evaluation_id=None):
    ranker_params(incumbent)
    ranker_params(candidate)
    if incumbent==candidate:
        raise ValueError('新旧排序须为不同版本')
    if not 1<=cutoff<=30:
        raise ValueError('评估截位为 1 到 30')
    if type(budget) is not int or not 0<=budget<=600:
        raise ValueError('补标名额无效')
    if not cases:
        raise ValueError('接班评估至少一单')
    if len(cases)>MAX_BATCH:
        raise ValueError('每次至多核验 60 单')
    keys=[case['key'] for case in cases]
    if len(set(keys))!=len(keys):
        raise ValueError('评估批次单号重复')

    views={}
    orders={}
    for case in cases:
        view,new_order,old_order=paired_orders(case['request'],records,cutoff,incumbent,candidate)
        views[case['key']]=view
        orders[case['key']]=(new_order,old_order)

    if inherit:
        for case in cases:
            labels.harvest(case['key'],case.get('judgments'),views[case['key']])
    for case_key,marks in (new_labels or {}).items():
        if case_key not in views:
            raise ValueError(f'补标单号不在批次 {case_key}')
        if not isinstance(marks,dict):
            raise ValueError('补标应为单号到标签表的映射')
        revisions={row.key:row.revision for row in views[case_key].rows}
        for deal,grade in marks.items():
            if deal not in revisions:
                raise ValueError(f'补标成交不在快照 {deal}')
            labels.register(case_key,deal,grade,revisions[deal])

    per_case=[]
    pending=[]
    valid_total=0
    expired=[]
    for case in cases:
        key=case['key']
        view=views[key]
        valid=labels.valid_for(key,view)
        valid_total+=len(valid)
        expired.extend(labels.expired_for(key,view))
        new_order,old_order=orders[key]
        constant,weights=case_delta(new_order,old_order,valid,cutoff)
        low,current,high=bounds(constant,weights)
        items=tuple(PendingItem(key,deal,coeff,new_rank,old_rank)
                    for deal,(coeff,new_rank,old_rank) in sorted(weights.items()))
        pending.extend(items)
        per_case.append(CaseBounds(key,view.stamp,new_order,old_order,low,current,high,items))

    decision=verdict([(entry.low,entry.current,entry.high) for entry in per_case])
    batch_low=sum(entry.low for entry in per_case)
    batch_current=sum(entry.current for entry in per_case)
    batch_high=sum(entry.high for entry in per_case)

    if evaluation_id is None:
        evaluation_id=derive_evaluation_id(keys,cutoff,incumbent,candidate,
                                           ((entry.case,entry.stamp) for entry in per_case))

    receipt={'evaluation_id':evaluation_id,'cutoff':cutoff,'budget':budget,
             'incumbent':incumbent,'candidate':candidate,
             'batch_delta':{'low':round(batch_low,6),'current':round(batch_current,6),'high':round(batch_high,6)},
             'per_case':[entry.as_receipt() for entry in per_case],
             'labels':{'valid':valid_total,'expired':len(expired),
                       'expired_items':[{'case':record.case,'deal':record.deal,'revision':record.revision}
                                        for record in expired]},
             'pending_total':len(pending)}

    if decision=='暂缓':
        plan=labeling_plan(pending,budget)
        return dict(receipt,status='暂缓',verdict=None,ruling=None,
                    active_ranker=rulings.active_ranker(incumbent),
                    labeling_plan=[item.as_receipt() for item in plan],
                    note='未标项仍可能翻转结论，暂缓切换')

    ruling=Ruling(evaluation_id,0,decision,candidate if decision=='接班' else incumbent,
                  incumbent,candidate,cutoff,batch_low,batch_high,tuple(per_case))
    existing=rulings.issued(evaluation_id)
    if existing is not None:
        return dict(receipt,status='维持原裁决',verdict=existing.verdict,ruling=existing.as_receipt(),
                    active_ranker=rulings.active_ranker(incumbent),labeling_plan=[],
                    note='同一评估已签发裁决，补标重跑不覆盖原裁决')
    stored=rulings.issue(ruling)
    return dict(receipt,status='已签发',verdict=stored.verdict,ruling=stored.as_receipt(),
                active_ranker=rulings.active_ranker(incumbent),labeling_plan=[],
                note='裁决已签发')
