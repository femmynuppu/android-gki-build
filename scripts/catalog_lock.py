"""Select a reviewed dependency lock for one catalog job in the runner's checkout."""
from pathlib import Path
import argparse
import json
import os
import re

CONFIG = Path(__file__).resolve().parents[1] / 'config'
COMMON = ('anykernel3', 'nomount', 'vpnhide', 'bbg', 'bakasu', 'kernel_patches', 'sukisu_patches', 'action_build')


def resolve(branch, config=CONFIG):
    base = json.loads((config / 'upstream-lock.json').read_text())
    reviewed = json.loads((config / 'upstream-lock-6.12.38.json').read_text())
    pins = json.loads((config / 'catalog-sources.json').read_text())
    if branch not in pins['susfs']:
        raise ValueError("The requested Android branch has no reviewed SUSFS revision")
    for name in COMMON:
        base[name] = reviewed[name]
    base['checked_at'] = pins['checked_at']
    base['susfs'] = {'url': reviewed['susfs']['url'], 'ref': 'gki-' + branch,
                     'commit': pins['susfs'][branch]}
    for name in (*COMMON, 'susfs'):
        if not re.fullmatch('[0-9a-f]{40}', base[name]['commit']):
            raise ValueError(f"Invalid commit for {name}")
    return base


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("branch")
    args = parser.parse_args()
    lock = resolve(args.branch)
    if os.environ.get("GITHUB_ACTIONS") != "true":
        print(json.dumps(lock, indent=2))
    else:
        key = lock['susfs']['ref']
        data, n = re.subn(rf'^{re.escape(key)}=.*$', key + '=' + lock['susfs']['commit'],
                         (CONFIG / 'config').read_text(), flags=re.M)
        if n != 1:
            raise ValueError('Expected one SUSFS entry for the requested branch')
        (CONFIG / 'upstream-lock.json').write_text(json.dumps(lock, indent=2) + '\n')
        (CONFIG / 'config').write_text(data)
