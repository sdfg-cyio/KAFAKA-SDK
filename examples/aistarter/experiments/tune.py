"""从 SDK 根目录运行。每个候选使用独立的临时工程。"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

project = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path.cwd()))
from kafaka.sdk import arena


def trial(weight, seed, destination):
    with tempfile.TemporaryDirectory() as temp:
        copy = shutil.copytree(project, Path(temp) / 'candidate', ignore=shutil.ignore_patterns('build', 'reports'))
        policy = copy / 'ai/decks/aist_bastion/deck.py'
        with policy.open('a', encoding='utf8') as stream:
            stream.write(f"\nW['threat'] = {weight}\n")
        report = arena.run(str(copy), opponents=['japan_burst', 'germany_panzer'], games=4, seed=seed, workers=2)
        if report.get('fatal') or any(game.get('error') or game.get('n_errors') for game in report['games']):
            raise RuntimeError(report.get('fatal') or '规划异常，停止选参')
        destination.write_text(json.dumps(report, ensure_ascii=False), encoding='utf8')
        return sum({'win': 1, 'draw': 0.5, 'loss': 0}[game['result']] for game in report['games'])


if __name__ == '__main__':
    output = project / 'reports'
    output.mkdir(exist_ok=True)
    scores = {weight: trial(weight, 7000, output / f'train-{weight}.json') for weight in (1.3, 1.0, 1.6)}
    best = max(scores, key=scores.get)
    print('筛选得分', scores, '候选', best)
    for label, weight in [('baseline', 1.3), ('candidate', best)]:
        print(label, trial(weight, 91000, output / f'{label}.json'))
