#!/home/avilash/anaconda3/envs/patchsum/bin/python
import json
import os
import random
from typing import Optional
from utils.util import hello, key_to_str
from pathlib import Path


def main(target_filepath='~/documents/git/patchsum/cves', seed=0xabcd):
    hello()
    target_path = os.path.expanduser(os.path.expandvars(target_filepath))
    target_path = Path(target_path)
    bug_types = ['bugs', 'sec_bugs']
    random.seed(seed)
    project_keys: Optional[set] = None
    bug_data = dict()
    for bug_type in bug_types:
        relation_data_filepath = target_path / f'{bug_type}_relations.json'
        with open(relation_data_filepath, 'r') as relation_data_file:
            relation_data = json.load(relation_data_file)
            bug_data[bug_type] = relation_data
            projects = relation_data.keys()
            if project_keys is None:
                project_keys = set(relation_data.keys())
            else:
                project_keys = project_keys.intersection(set(relation_data.keys()))
            print(f'{bug_type}: {len(projects)} projects')
    assert project_keys is not None
    project_keys: list = list(sorted(project_keys))
    visited = set()
    commit_pairs = []
    extra_iterations = 0
    while len(commit_pairs) < 10000 and extra_iterations < 100000:
        key = project_keys[random.randrange(len(project_keys))]
        paired_commits = []
        for bug_type in bug_types:
            bug_commits = bug_data[bug_type][key]
            paired_commits.append((key, bug_commits[random.randrange(len(bug_commits))]))
        if any([paired_commit in visited for paired_commit in paired_commits]):
            extra_iterations += 1
            continue
        else:
            extra_iterations = 0
            commit_pairs.append(tuple(paired_commits))
            for paired_commit in paired_commits:
                visited.add(paired_commit)
        # print(paired_commits)
    print(f'Generated {len(commit_pairs)} commit pairs')
    for index, bug_type in enumerate(bug_types):
        with open(target_path / f'paired_commits_for_prompting_{bug_type}.json', 'w') as target_file:
            commits = []
            for commit_pair in commit_pairs:
                commits.append(commit_pair[index])
            json.dump(commits, target_file, indent=4, sort_keys=True)

if __name__ == '__main__':
    from utils import run
    run(main)

