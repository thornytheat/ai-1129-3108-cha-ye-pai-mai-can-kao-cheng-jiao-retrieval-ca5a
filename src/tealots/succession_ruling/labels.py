import json
from pathlib import Path

from .contracts import LabelRecord


class LabelBook:
    """人工标签账：标签按成交修订号登记，上游成交版本更新后旧标签失效。"""

    def __init__(self, records=(), path=None):
        self._path=Path(path) if path is not None else None
        self._labels={}
        for record in records:
            self.register(record.case,record.deal,record.grade,record.revision)

    def register(self, case, deal, grade, revision):
        if type(grade) is not int or not 0<=grade<=3:
            raise ValueError('预期人工标签 0–3')
        if type(revision) is not int or revision<=0:
            raise ValueError('标签须绑定有效修订号')
        key=(case,deal)
        existing=self._labels.get(key)
        if existing is not None and existing.revision==revision and existing.grade!=grade:
            raise ValueError(f'同一成交版本已标签不可改判 {case}/{deal}')
        self._labels[key]=LabelRecord(case,deal,grade,revision)

    def harvest(self, case, judgments, view):
        """继承既有标签：只补缺，不把已登记标签改绑到新修订号。"""
        revisions={row.key:row.revision for row in view.rows}
        for deal,grade in (judgments or {}).items():
            if deal in revisions and (case,deal) not in self._labels:
                self.register(case,deal,grade,revisions[deal])

    def valid_for(self, case, view):
        revisions={row.key:row.revision for row in view.rows}
        return {deal:record.grade for (owner,deal),record in self._labels.items()
                if owner==case and revisions.get(deal)==record.revision}

    def expired_for(self, case, view):
        revisions={row.key:row.revision for row in view.rows}
        return tuple(record for (owner,deal),record in sorted(self._labels.items())
                     if owner==case and revisions.get(deal)!=record.revision)

    def __len__(self):
        return len(self._labels)

    def as_records(self):
        return [self._labels[key] for key in sorted(self._labels)]

    def dump(self, path=None):
        target=Path(path) if path is not None else self._path
        if target is None:
            return
        target.parent.mkdir(parents=True,exist_ok=True)
        payload=[{'case':r.case,'deal':r.deal,'grade':r.grade,'revision':r.revision} for r in self.as_records()]
        scratch=target.with_name(target.name+'.tmp')
        scratch.write_text(json.dumps(payload,ensure_ascii=False,indent=1),encoding='utf-8')
        scratch.replace(target)

    @classmethod
    def load(cls, path):
        source=Path(path)
        if not source.exists():
            return cls(path=source)
        from ..settings import read_json
        raw=read_json(source)
        if not isinstance(raw,list):
            raise ValueError('标签账应为记录列表')
        return cls((LabelRecord(entry['case'],entry['deal'],entry['grade'],entry['revision']) for entry in raw),path=source)
