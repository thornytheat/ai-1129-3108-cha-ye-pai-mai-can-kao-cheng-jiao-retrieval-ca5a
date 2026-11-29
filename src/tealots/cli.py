from argparse import ArgumentParser
from enum import Enum
from pathlib import Path
import json
import sys

from .flow import replay,run_search,sample_case
from .settings import TITLE,case_records,read_json,source_records
from .succession_ruling.book import RulingBook
from .succession_ruling.labels import LabelBook
from .succession_ruling.service import DEFAULT_CANDIDATE,default_labels_path,default_rulings_path,run_succession
from .valuation_request.contracts import RequestError
from .weighted_estimate.service import DEFAULT_RANKER,RANKER_PROFILES

Phase=Enum('Phase',{token:token for token in ('request','snapshot','recall','eligibility','ranking','audit')},type=str)


def cli_parser():
    common=ArgumentParser(add_help=False)
    common.add_argument('--ledger',type=Path)
    phases=ArgumentParser(add_help=False)
    phases.add_argument('--stage',choices=[member.value for member in Phase],default='audit')
    phases.add_argument('--ranker',choices=sorted(RANKER_PROFILES),default=None)
    root=ArgumentParser(prog='tealots',description=TITLE)
    routes=root.add_subparsers(dest='mode',required=True)
    routes.add_parser('cases')
    sample=routes.add_parser('search',parents=[common,phases]); sample.add_argument('case',nargs='?',default='primary')
    request=routes.add_parser('inspect',parents=[common,phases]); request.add_argument('request',type=Path)
    metric=routes.add_parser('evaluate',parents=[common]); metric.add_argument('--cutoff',type=int,default=5)
    handover=routes.add_parser('succeed',parents=[common])
    handover.add_argument('--cutoff',type=int,default=5)
    handover.add_argument('--budget',type=int,default=4)
    handover.add_argument('--incumbent',choices=sorted(RANKER_PROFILES),default=DEFAULT_RANKER)
    handover.add_argument('--candidate',choices=sorted(RANKER_PROFILES),default=DEFAULT_CANDIDATE)
    handover.add_argument('--labels',type=Path,help='本轮补标文件：{单号:{成交号:标签}}')
    handover.add_argument('--rulings',type=Path,help='裁决簿路径，默认 workbench')
    handover.add_argument('--labels-db',type=Path,help='标签账路径，默认 workbench')
    handover.add_argument('--no-inherit',action='store_true',help='不继承样例单既有标签')
    return root


def serving_ranker(options):
    if getattr(options,'ranker',None):
        return options.ranker
    return RulingBook(default_rulings_path()).active_ranker(DEFAULT_RANKER)


def compile_report(options):
    match options.mode:
        case 'cases':
            return [{field:case[field] for field in ('request','key','label')} for case in case_records()]
        case 'evaluate':
            dataset=source_records(options.ledger)
            return replay(case_records(),dataset,options.cutoff)
        case 'succeed':
            dataset=source_records(options.ledger)
            rulings=RulingBook(options.rulings or default_rulings_path())
            labels=LabelBook.load(options.labels_db or default_labels_path())
            fresh=read_json(options.labels) if options.labels else None
            if fresh is not None and not isinstance(fresh,dict):
                raise ValueError('补标文件应为单号到标签表的映射')
            receipt=run_succession(dataset,case_records(),labels,rulings,cutoff=options.cutoff,budget=options.budget,
                                   incumbent=options.incumbent,candidate=options.candidate,new_labels=fresh,
                                   inherit=not options.no_inherit)
            labels.dump()
            return receipt
        case 'inspect':
            lookup=read_json(options.request)
        case 'search':
            lookup=sample_case(options.case)['request']
    stage=Phase(options.stage)
    business=run_search(lookup,source_records(options.ledger),serving_ranker(options))
    return business.stage(stage.value)


def main(argv=None):
    options=cli_parser().parse_args(argv)
    output=sys.stdout
    try:
        data=compile_report(options)
    except RequestError as rejected:
        data={'fields':rejected.errors,'code':'REQUEST_INVALID'}
        output=sys.stderr
    except (ValueError,KeyError,OSError) as rejected:
        data={'reason':str(rejected),'code':'OPERATION_FAILED'}
        output=sys.stderr
    output.write(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
    return 2 if output is sys.stderr else 0


if __name__=='__main__':
    sys.exit(main())
