import json

from fastapi.testclient import TestClient

from tealots import api
from tealots.cli import main
from tealots.settings import case_records
from tealots.succession_ruling.book import RulingBook
from tealots.succession_ruling.contracts import Ruling
from tealots.succession_ruling.labels import LabelBook


def fresh_books(monkeypatch):
    rulings, labels = RulingBook(), LabelBook()
    monkeypatch.setattr(api, 'RULINGS', rulings)
    monkeypatch.setattr(api, 'LABELS', labels)
    return rulings, labels


def test_online_search_follows_issued_ruling(monkeypatch):
    rulings, _ = fresh_books(monkeypatch)
    client = TestClient(api.app)
    payload = case_records()[0]['request']
    assert client.post('/api/v1/search', json=payload).json()['ranking_profile'] == 'v1'
    rulings.issue(Ruling('E1', 0, '接班', 'v2', 'v1', 'v2', 5, 0.5, 0.5, ()))
    assert client.post('/api/v1/search', json=payload).json()['ranking_profile'] == 'v2'
    assert client.get('/api/v1/cases/primary/result').json()['ranking_profile'] == 'v2'


def test_succession_endpoint_roundtrip(monkeypatch):
    fresh_books(monkeypatch)
    client = TestClient(api.app)
    first = client.post('/api/v1/succession', json={'budget': 0})
    assert first.status_code == 200
    body = first.json()
    assert body['status'] == '已签发' and body['verdict'] == '留任'  # 样例数据两序一致，无净提升
    again = client.post('/api/v1/succession', json={'budget': 0})
    assert again.json()['status'] == '维持原裁决'  # 重跑不覆盖原裁决
    board = client.get('/api/v1/succession/rulings').json()
    assert len(board['rulings']) == 1 and board['active_ranker'] == 'v1'


def test_succession_endpoint_validates_input(monkeypatch):
    fresh_books(monkeypatch)
    client = TestClient(api.app)
    assert client.post('/api/v1/succession', json={'incumbent': 'nope'}).status_code == 422
    assert client.post('/api/v1/succession', json={'cases': ['nope']}).status_code == 404
    outside = client.post('/api/v1/succession', json={'labels': {'primary': {'L-99': 2}}})
    assert outside.status_code == 422


def test_cli_succeed_roundtrip(tmp_path, capsys):
    rulings, labels = tmp_path / 'rulings.json', tmp_path / 'labels.json'
    assert main(['succeed', '--rulings', str(rulings), '--labels-db', str(labels)]) == 0
    first = json.loads(capsys.readouterr().out)
    assert first['status'] == '已签发' and first['verdict'] == '留任'
    assert main(['succeed', '--rulings', str(rulings), '--labels-db', str(labels)]) == 0
    assert json.loads(capsys.readouterr().out)['status'] == '维持原裁决'
    assert rulings.exists() and labels.exists()


def test_cli_search_with_explicit_ranker(capsys):
    assert main(['search', 'primary', '--ranker', 'v2']) == 0
    assert json.loads(capsys.readouterr().out)['ranking_profile'] == 'v2'
