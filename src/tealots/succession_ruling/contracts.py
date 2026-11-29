from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class LabelRecord:
    """一条人工标签：绑定成交修订号，上游版本更新后自动失效。"""
    case: str
    deal: str
    grade: int
    revision: int


@dataclass(frozen=True, slots=True)
class PendingItem:
    """截位内未标项：weight 为其标签在单票差量 Δ 中的系数。"""
    case: str
    deal: str
    weight: float
    new_rank: int | None
    old_rank: int | None

    @property
    def swing(self):
        return 7*abs(self.weight)

    @property
    def effect(self):
        return '证实提升' if self.weight>0 else '排查退步'

    def as_receipt(self):
        return {'case':self.case,'deal':self.deal,'weight':round(self.weight,6),
                'swing':round(self.swing,6),'new_rank':self.new_rank,'old_rank':self.old_rank,
                'effect':self.effect}

    def as_state(self):
        return {'case':self.case,'deal':self.deal,'weight':self.weight,
                'new_rank':self.new_rank,'old_rank':self.old_rank}


@dataclass(frozen=True, slots=True)
class CaseBounds:
    """单票结论区间：新旧排序共用同一快照与截位，Δ 为截位内 DCG 差。"""
    case: str
    stamp: str
    new_order: tuple[str, ...]
    old_order: tuple[str, ...]
    low: float
    current: float
    high: float
    pending: tuple[PendingItem, ...]

    def as_receipt(self):
        return {'case':self.case,'snapshot_stamp':self.stamp,
                'new_order':list(self.new_order),'old_order':list(self.old_order),
                'delta':{'low':round(self.low,6),'current':round(self.current,6),'high':round(self.high,6)},
                'pending':[item.as_receipt() for item in self.pending]}

    def as_state(self):
        return {'case':self.case,'stamp':self.stamp,'new_order':list(self.new_order),
                'old_order':list(self.old_order),'low':self.low,'current':self.current,
                'high':self.high,'pending':[item.as_state() for item in self.pending]}


@dataclass(frozen=True, slots=True)
class Ruling:
    """已签发的排序接班裁决：只增不改，在线检索按 active_ranker 供数。"""
    evaluation_id: str
    sequence: int
    verdict: str
    active_ranker: str
    incumbent: str
    candidate: str
    cutoff: int
    batch_low: float
    batch_high: float
    per_case: tuple[CaseBounds, ...]

    def as_receipt(self):
        return {'evaluation_id':self.evaluation_id,'sequence':self.sequence,'verdict':self.verdict,
                'active_ranker':self.active_ranker,'incumbent':self.incumbent,'candidate':self.candidate,
                'cutoff':self.cutoff,
                'batch_delta':{'low':round(self.batch_low,6),'high':round(self.batch_high,6)},
                'per_case':[case.as_receipt() for case in self.per_case]}

    def as_state(self):
        return {'evaluation_id':self.evaluation_id,'sequence':self.sequence,'verdict':self.verdict,
                'active_ranker':self.active_ranker,'incumbent':self.incumbent,'candidate':self.candidate,
                'cutoff':self.cutoff,'batch_low':self.batch_low,'batch_high':self.batch_high,
                'per_case':[case.as_state() for case in self.per_case]}

    @staticmethod
    def from_state(state):
        per_case=tuple(CaseBounds(entry['case'],entry['stamp'],tuple(entry['new_order']),tuple(entry['old_order']),
                                  entry['low'],entry['current'],entry['high'],
                                  tuple(PendingItem(item['case'],item['deal'],item['weight'],item['new_rank'],item['old_rank'])
                                        for item in entry['pending']))
                       for entry in state['per_case'])
        return Ruling(state['evaluation_id'],state['sequence'],state['verdict'],state['active_ranker'],
                      state['incumbent'],state['candidate'],state['cutoff'],state['batch_low'],state['batch_high'],per_case)
