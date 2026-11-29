# 业务模块与边界测试

领域 `AI/ML` · 子方向 `搜索与推荐`。

## 功能模块

| 编号 | 业务子包 | 职责 | 核心文件 | 测试 |
|---|---|---|---|---|
| M1 | valuation_request | 审价申请约束与归一化 | `src/tealots/valuation_request/parsing.py` | `tests/test_valuation_request.py` |
| M2 | hammer_register | 按查询时间重建版本与隔离脏行 | `src/tealots/hammer_register/mapping.py` | `tests/test_hammer_register.py` |
| M3 | terroir_similarity | 关键词和业务结构多路检索 | `src/tealots/terroir_similarity/matching.py` | `tests/test_terroir_similarity.py` |
| M4 | comparable_gate | 业务硬约束与裁决理由 | `src/tealots/comparable_gate/rules.py` | `tests/test_comparable_gate.py` |
| M5 | weighted_estimate | 业务价值重排和结果摘要 | `src/tealots/weighted_estimate/scoring.py` | `tests/test_weighted_estimate.py` |
| M6 | valuation_review | 批内守恒、基线对比与结果复核 | `src/tealots/valuation_review/metrics.py` | `tests/test_valuation_review.py` |
| M7 | succession_ruling | 排序接班裁决、标签版本与补标调度 | `src/tealots/succession_ruling/analysis.py` | `tests/test_succession_ruling.py` |

## 风险与验证

| 编号 | 业务风险 | 处理位置 | 测试 |
|---|---|---|---|
| TRAP-45 | 全角、组合字符使查询证据偏移 | `src/tealots/valuation_request/parsing.py` | `tests/test_valuation_request.py::test_original_offsets` |
| TRAP-42 | 未来版本污染索引 | `src/tealots/terroir_similarity/matching.py` | `tests/test_terroir_similarity.py::test_session_uses_historical_index` |
| TRAP-25 | 同一版本冲突时任取一条 | `src/tealots/hammer_register/mapping.py` | `tests/test_hammer_register.py::test_conflicting_revisions_are_isolated` |
| TRAP-23 | 生效窗口端点双算 | `src/tealots/hammer_register/mapping.py` | `tests/test_hammer_register.py::test_exact_effective_end_belongs_to_next_window` |
| TRAP-50 | 把关键词与业务原始得分直接相加 | `src/tealots/terroir_similarity/matching.py` | `tests/test_terroir_similarity.py::test_rank_fusion_is_scale_invariant` |
| TRAP-43 | 无正例单据评估除零 | `src/tealots/valuation_review/metrics.py` | `tests/test_valuation_review.py::test_empty_truth_kept_as_separate_slice` |
| TRAP-53 | 回放顺序改变单据得分 | `src/tealots/valuation_review/metrics.py` | `tests/test_valuation_review.py::test_batch_does_not_change_short_request` |
| TRAP-61 | 上游成交版本更新后误用旧标签 | `src/tealots/succession_ruling/labels.py` | `tests/test_succession_ruling.py::test_upstream_revision_expires_label` |
| TRAP-62 | 补标重跑覆盖已签发裁决 | `src/tealots/succession_ruling/book.py` | `tests/test_succession_ruling.py::test_issued_ruling_cannot_be_overwritten` |
| TRAP-63 | 新旧排序用了不同快照或截位 | `src/tealots/succession_ruling/service.py` | `tests/test_succession_ruling.py::test_paired_rankings_share_snapshot_and_cutoff` |
| TRAP-64 | 补标名额由人工指定而非系统安排 | `src/tealots/succession_ruling/analysis.py` | `tests/test_succession_ruling.py::test_plan_picks_largest_swing_with_one_slot` |
