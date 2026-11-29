from copy import deepcopy
from math import isclose, log2
from types import SimpleNamespace

import pytest

from tealots.settings import case_records, source_records
from tealots.succession_ruling.analysis import bounds, case_delta, labeling_plan, positions, verdict
from tealots.succession_ruling.book import RulingBook
from tealots.succession_ruling.contracts import PendingItem, Ruling
from tealots.succession_ruling.labels import LabelBook
from tealots.succession_ruling.service import run_succession
from tealots.weighted_estimate.service import RANKER_PROFILES


@pytest.fixture
def ranker_pair(monkeypatch):
    monkeypatch.setitem(RANKER_PROFILES, 'old_x', {'mix': 1.0, 'repeat_cost': 0.0})
    monkeypatch.setitem(RANKER_PROFILES, 'new_x', {'mix': 0.0, 'repeat_cost': 0.0})
    return 'old_x', 'new_x'


def primary_case():
    return next(case for case in case_records() if case['key'] == 'primary')


def stub_view(revisions):
    return SimpleNamespace(rows=[SimpleNamespace(key=key, revision=rev) for key, rev in revisions.items()])


def steer(plan, improve):
    marks = {}
    for item in plan:
        confirming = item['effect'] == '证实提升'
        grade = (3 if confirming else 0) if improve else (0 if confirming else 3)
        marks.setdefault(item['case'], {})[item['deal']] = grade
    return marks


def make_ruling(eid, active='v2', decision='接班'):
    return Ruling(eid, 0, decision, active, 'v1', 'v2', 5, 0.5, 0.5, ())


# ---------- 差量与结论 ----------

def test_positions_dedup_and_cutoff():
    assert positions(['x', 'x', 'y', 'z'], 2) == {'x': 1, 'y': 2}


def test_case_delta_matches_manual_dcg():
    constant, weights = case_delta(['a', 'b'], ['b', 'a'], {'a': 3, 'b': 1}, 2)
    assert weights == {}
    assert isclose(constant, 6 - 6 / log2(3))


def test_shared_deal_single_pending_entry():
    # 两版共有的同一笔成交在同一单只补标一次
    constant, weights = case_delta(['x', 'y'], ['y', 'x', 'z'], {}, 3)
    assert constant == 0
    assert sorted(weights) == ['x', 'y', 'z']
    assert weights['z'][1] is None and weights['z'][2] == 3


def test_bounds_exact_for_linear_delta():
    low, current, high = bounds(1.0, {'x': (0.5, 1, None), 'y': (-0.25, None, 2)})
    assert (low, current, high) == (-0.75, 1.0, 4.5)


def test_verdict_requires_batch_gain_and_no_regression():
    assert verdict([(0.5, 0.5, 0.5), (0.0, 0.0, 0.0)]) == '接班'
    assert verdict([(2.0, 2.0, 2.0), (-1.0, -1.0, -1.0)]) == '留任'  # 整批为正但逐单有降
    assert verdict([(-0.5, -0.5, -0.1), (0.0, 0.0, 0.0)]) == '留任'  # 整批无净提升
    assert verdict([(0.5, 0.5, 0.5), (-0.1, 0.0, 0.1)]) == '暂缓'    # 未标项还能翻转结论


def test_plan_picks_largest_swing_with_one_slot():
    top = PendingItem('c1', 'd1', 1.0, 1, None)            # 补头名可能证实整批提升
    other = PendingItem('c2', 'd2', -1 / log2(3), None, 2)  # 补另一单可能查出退步
    assert labeling_plan([other, top], 1) == (top,)
    assert labeling_plan([other, top], 2) == (top, other)
    flipped = PendingItem('c2', 'd3', -1.0, None, 1)
    assert labeling_plan([other, flipped], 1) == (flipped,)
    tie = PendingItem('a', 'd9', 1.0, 1, None)
    assert labeling_plan([top, tie], 1) == (tie,)  # 同幅按单号、成交号定序


# ---------- 标签账 ----------

def test_upstream_revision_expires_label():
    book = LabelBook()
    book.register('primary', 'L-11', 3, 1)
    assert book.valid_for('primary', stub_view({'L-11': 1})) == {'L-11': 3}
    changed = stub_view({'L-11': 2})  # 上游成交版本更新后旧标签失效
    assert book.valid_for('primary', changed) == {}
    assert [record.deal for record in book.expired_for('primary', changed)] == ['L-11']


def test_same_version_relabel_rejected_new_version_allowed():
    book = LabelBook()
    book.register('primary', 'L-11', 3, 1)
    with pytest.raises(ValueError, match='不可改判'):
        book.register('primary', 'L-11', 2, 1)
    book.register('primary', 'L-11', 2, 2)
    assert book.valid_for('primary', stub_view({'L-11': 2})) == {'L-11': 2}


def test_harvest_never_rebinds_existing_label():
    book = LabelBook()
    book.harvest('primary', {'L-11': 3}, stub_view({'L-11': 1}))
    book.harvest('primary', {'L-11': 3}, stub_view({'L-11': 2}))
    assert book.expired_for('primary', stub_view({'L-11': 2}))[0].revision == 1


# ---------- 裁决簿 ----------

def test_issued_ruling_cannot_be_overwritten():
    book = RulingBook()
    assert book.issue(make_ruling('E1')).sequence == 1
    with pytest.raises(ValueError, match='已签发裁决不可覆盖'):
        book.issue(make_ruling('E1'))
    assert book.active_ranker('v1') == 'v2'
    assert book.issue(make_ruling('E2', active='v1', decision='留任')).sequence == 2
    assert book.active_ranker('v1') == 'v1'  # 在线检索按最新裁决供数


def test_rulings_persist_and_restore(tmp_path):
    path = tmp_path / 'rulings.json'
    RulingBook(path).issue(make_ruling('E1'))
    restored = RulingBook(path)
    assert restored.issued('E1').verdict == '接班'
    assert restored.active_ranker('v1') == 'v2'
    with pytest.raises(ValueError, match='已签发裁决不可覆盖'):
        restored.issue(make_ruling('E1'))


# ---------- 批量评估编排 ----------

def test_paired_rankings_share_snapshot_and_cutoff(ranker_pair):
    old, new = ranker_pair
    receipt = run_succession(source_records(), case_records(), LabelBook(), RulingBook(),
                             cutoff=3, budget=0, incumbent=old, candidate=new, inherit=True)
    from tealots.hammer_register.service import snapshot
    from tealots.valuation_request.service import parse
    for entry in receipt['per_case']:
        case = next(row for row in case_records() if row['key'] == entry['case'])
        view = snapshot(source_records(), parse(case['request']).as_of)
        assert entry['snapshot_stamp'] == view.stamp  # 新旧排序用同一份成交快照
        assert len(entry['new_order']) <= 3 and len(entry['old_order']) <= 3  # 相同截位
    assert receipt['cutoff'] == 3


def test_defer_label_by_plan_then_switch(ranker_pair):
    old, new = ranker_pair
    labels, rulings = LabelBook(), RulingBook()
    cases = [primary_case()]
    first = run_succession(source_records(), cases, labels, rulings,
                           cutoff=5, budget=1, incumbent=old, candidate=new)
    assert first['status'] == '暂缓'  # 未标项还能翻转结论
    assert first['pending_total'] == 2
    assert len(first['labeling_plan']) == 1  # 只剩一个名额时由系统安排补哪笔
    assert first['labeling_plan'][0]['deal'] == 'L-31'
    assert first['labeling_plan'][0]['effect'] == '排查退步'
    receipt, rounds = first, 0
    while receipt['status'] == '暂缓' and rounds < 6:
        receipt = run_succession(source_records(), cases, labels, rulings, cutoff=5, budget=1,
                                 incumbent=old, candidate=new,
                                 new_labels=steer(receipt['labeling_plan'], improve=True))
        rounds += 1
    assert receipt['status'] == '已签发'
    assert receipt['verdict'] == '接班'
    assert rulings.active_ranker(old) == new
    again = run_succession(source_records(), cases, labels, rulings, cutoff=5, budget=1,
                           incumbent=old, candidate=new, new_labels={'primary': {'L-11': 0}})
    assert again['status'] == '维持原裁决'  # 补标重跑不得覆盖已签发的原裁决
    assert again['evaluation_id'] == receipt['evaluation_id']
    assert again['ruling'] == receipt['ruling']
    assert len(rulings) == 1


def test_rerun_with_forced_id_keeps_original_ruling(ranker_pair):
    old, new = ranker_pair
    labels, rulings = LabelBook(), RulingBook()
    first = run_succession(source_records(), [primary_case()], labels, rulings,
                           cutoff=5, budget=0, incumbent=old, candidate=new, inherit=True)
    assert first['status'] == '已签发' and first['verdict'] == '留任'
    rerun = run_succession(source_records(), case_records(), labels, rulings, cutoff=5, budget=0,
                           incumbent=old, candidate=new, inherit=True,
                           evaluation_id=first['evaluation_id'])
    assert rerun['status'] == '维持原裁决'
    assert rerun['ruling'] == first['ruling']
    assert len(rerun['ruling']['per_case']) == 1  # 原裁决证据不被重跑改写
    assert len(rulings) == 1


def test_keep_incumbent_when_candidate_cannot_win(ranker_pair):
    old, new = ranker_pair
    labels, rulings = LabelBook(), RulingBook()
    cases = [primary_case()]
    receipt = run_succession(source_records(), cases, labels, rulings,
                             cutoff=5, budget=1, incumbent=old, candidate=new)
    while receipt['status'] == '暂缓':
        receipt = run_succession(source_records(), cases, labels, rulings, cutoff=5, budget=1,
                                 incumbent=old, candidate=new,
                                 new_labels=steer(receipt['labeling_plan'], improve=False))
    assert receipt['status'] == '已签发'
    assert receipt['verdict'] == '留任'
    assert rulings.active_ranker(old) == old


def test_shared_deal_labeled_once_in_plan(ranker_pair):
    old, new = ranker_pair
    receipt = run_succession(source_records(), [primary_case()], LabelBook(), RulingBook(),
                             cutoff=5, budget=600, incumbent=old, candidate=new)
    pending = receipt['per_case'][0]['pending']
    deals = [item['deal'] for item in pending]
    assert len(deals) == len(set(deals))
    shared = next(item for item in pending if item['deal'] == 'L-31')
    assert shared['new_rank'] == 3 and shared['old_rank'] == 2


def test_upstream_update_expires_labels_and_starts_new_evaluation(ranker_pair):
    old, new = ranker_pair
    records = source_records()
    labels, rulings = LabelBook(), RulingBook()
    first = run_succession(records, case_records(), labels, rulings,
                           cutoff=5, budget=0, incumbent=old, candidate=new, inherit=True)
    assert first['status'] == '已签发' and first['verdict'] == '留任'
    assert first['labels'] == {'valid': 4, 'expired': 0, 'expired_items': []}
    bumped = deepcopy(records)
    bumped.append({'id': 'L-11', 'revision': 3, 'published_at': '2026-11-29T10:00:00+08:00',
                   'effective_from': '2026-11-29T09:00:00+08:00', 'effective_to': None, 'status': 'live',
                   'title': '翁家山明前二级箱 · 早盘修订', 'index_text': '西湖 龙井 明前 烘炒', 'group': '翁家山',
                   'facts': {'region': '西湖', 'cultivar': '龙井43', 'process': '烘炒', 'grade': 2,
                             'grams': 2400, 'age': 6, 'hammer': 1880, 'sold': True, 'affiliated': False}})
    second = run_succession(bumped, case_records(), labels, rulings,
                            cutoff=5, budget=0, incumbent=old, candidate=new, inherit=True)
    assert second['evaluation_id'] != first['evaluation_id']  # 成交快照变更即新评估
    expired = {(item['case'], item['deal']) for item in second['labels']['expired_items']}
    assert ('primary', 'L-11') in expired and ('secondary', 'L-11') in expired
    assert second['labels']['valid'] == 2
    assert len(rulings) == 2  # 原裁决保留，新评估另行签发


def test_evaluation_id_tracks_cutoff(ranker_pair):
    old, new = ranker_pair
    base = run_succession(source_records(), case_records(), LabelBook(), RulingBook(),
                          cutoff=5, budget=0, incumbent=old, candidate=new, inherit=True)
    other = run_succession(source_records(), case_records(), LabelBook(), RulingBook(),
                           cutoff=3, budget=0, incumbent=old, candidate=new, inherit=True)
    assert base['evaluation_id'] != other['evaluation_id']


def test_label_outside_snapshot_rejected(ranker_pair):
    old, new = ranker_pair
    with pytest.raises(ValueError, match='补标成交不在快照'):
        run_succession(source_records(), [primary_case()], LabelBook(), RulingBook(),
                       cutoff=5, budget=0, incumbent=old, candidate=new,
                       new_labels={'primary': {'L-99': 2}})


def test_ranker_profiles_validated():
    with pytest.raises(ValueError, match='未知排序版本'):
        run_succession(source_records(), [primary_case()], LabelBook(), RulingBook(),
                       cutoff=5, budget=0, incumbent='v1', candidate='nope')
    with pytest.raises(ValueError, match='新旧排序须为不同版本'):
        run_succession(source_records(), [primary_case()], LabelBook(), RulingBook(),
                       cutoff=5, budget=0, incumbent='v1', candidate='v1')
