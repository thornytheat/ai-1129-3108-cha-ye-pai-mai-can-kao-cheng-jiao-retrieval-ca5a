import json
from dataclasses import replace
from pathlib import Path

from .contracts import Ruling


class RulingBook:
    """排序接班裁决簿：只增不改，同一评估补标重跑不得覆盖已签发的原裁决。"""

    def __init__(self, path=None):
        self._path=Path(path) if path is not None else None
        self._rulings={}
        self._sequence=0
        if self._path is not None and self._path.exists():
            from ..settings import read_json
            raw=read_json(self._path)
            if not isinstance(raw,list):
                raise ValueError('裁决簿应为裁决列表')
            for entry in raw:
                ruling=Ruling.from_state(entry)
                if ruling.evaluation_id in self._rulings:
                    raise ValueError('裁决簿存在重复评估编号')
                self._rulings[ruling.evaluation_id]=ruling
                self._sequence=max(self._sequence,ruling.sequence)

    def issue(self, ruling):
        if ruling.evaluation_id in self._rulings:
            raise ValueError('已签发裁决不可覆盖')
        stored=replace(ruling,sequence=self._sequence+1)
        self._rulings[stored.evaluation_id]=stored
        self._sequence=stored.sequence
        self._persist()
        return stored

    def issued(self, evaluation_id):
        return self._rulings.get(evaluation_id)

    def active_ranker(self, default):
        if not self._rulings:
            return default
        return max(self._rulings.values(),key=lambda ruling: ruling.sequence).active_ranker

    def __len__(self):
        return len(self._rulings)

    def as_receipt(self):
        return [ruling.as_receipt() for ruling in sorted(self._rulings.values(),key=lambda ruling: ruling.sequence)]

    def _persist(self):
        if self._path is None:
            return
        self._path.parent.mkdir(parents=True,exist_ok=True)
        payload=[ruling.as_state() for ruling in sorted(self._rulings.values(),key=lambda ruling: ruling.sequence)]
        scratch=self._path.with_name(self._path.name+'.tmp')
        scratch.write_text(json.dumps(payload,ensure_ascii=False,indent=1),encoding='utf-8')
        scratch.replace(self._path)
