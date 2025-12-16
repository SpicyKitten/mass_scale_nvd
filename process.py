#!/home/avilash/anaconda3/envs/patchsum/bin/python
import ast
import os
import json
from collections import Counter, defaultdict
from pathlib import Path
from utils.util import hello

def main(target_filepath='~/documents/git/patchsum/cves'):
    hello()
    target_path = os.path.expanduser(os.path.expandvars(target_filepath))
    target_path = Path(target_path)
    with open(target_path / 'related_vulnerable_commits.json') as vuln_file:
        vuln_data = json.load(vuln_file)
    with open(target_path / 'related_buggy_commits.json') as bug_file:
        bug_data = json.load(bug_file)
    with open(target_path / 'buggy_commit_metadata.json') as bug_metadata_file:
        bug_metadata = json.load(bug_metadata_file)
    with open(target_path / 'hash_to_cwe_id.json') as cwe_id_file:
        cwe_id_data = json.load(cwe_id_file)
    print(f'Number of repositories with vulnerability fix commits: {len(vuln_data.keys())}')
    print(f'Number of repositories with bug-related commits: {len(bug_data.keys())}')
    unique_bug_repos = set()
    for commit_hash in bug_metadata.keys():
        metadata = bug_metadata[commit_hash]['metadata']
        unique_bug_repos.add((metadata['repo'], metadata['user']))
    print(f'Number of unique repositories associated with bug-related commits: {len(unique_bug_repos)}')
    reversed_key_vuln = dict()
    for repo, hashes in vuln_data.items():
        for commit_hash in hashes:
            reversed_key_vuln[commit_hash] = repo
    unique_vuln_repos = set()
    for commit_hash, repo in reversed_key_vuln.items():
        unique_vuln_repos.add(repo)
    print(f'Number of unique repositories associated with vulnerability-related commits: {len(unique_vuln_repos)}')
    print(f'Number of unique bug hashes prior to processing: {len(bug_metadata.keys())}')
    print(f'Number of unique vulnerability hashes prior to processing: {len(reversed_key_vuln.keys())}')
    bug_vuln_overlap = set()
    for commit_hash in bug_metadata.keys():
        if commit_hash in reversed_key_vuln.keys():
            bug_vuln_overlap.add(commit_hash)
    for commit_hash in bug_vuln_overlap:
        del bug_metadata[commit_hash]
    to_delete = set()
    for key, hashes in bug_data.items():
        bug_data[key] = [commit_hash for commit_hash in bug_data[key] if commit_hash not in bug_vuln_overlap]
        if not bug_data[key]:
            to_delete.add(key)
    for key in to_delete:
        del bug_data[key]
    print(f'Number of bug-related commits which also corresponded to a vulnerability-related patch: {len(bug_vuln_overlap)}')
    print(f'Number of unique bug hashes after removing vulnerability-related patch commit hashes: {len(bug_metadata.keys())}')
    stem_counts = Counter()
    for key, values in bug_metadata.items():
        stems = values['bug_stems']
        for stem in stems:
            stem_counts[stem] += 1
    print('Stem counts:')
    print(stem_counts)
    project_counts_vuln = Counter()
    project_counts_bug = Counter()
    for commit_hash, project_tuple in reversed_key_vuln.items():
        project_tuple = ast.literal_eval(project_tuple)
        user, project = project_tuple
        project_counts_vuln[f'{user}/{project}'] += 1
    for commit_hash, data in bug_metadata.items():
        project = data['metadata']['repo']
        user = data['metadata']['user']
        project_counts_bug[f'{user}/{project}'] += 1
    print('Project counts for vulnerability-related commits computed')
    with open(target_path / 'project_counts_vuln.json', 'w') as target_file:
        json.dump(dict(project_counts_vuln.most_common()), target_file, indent=4)
    print('Project counts for bug-related commits computed')
    with open(target_path / 'project_counts_bug.json', 'w') as target_file:
        json.dump(dict(project_counts_bug.most_common()), target_file, indent=4)
    cwe_id_count = Counter()
    for commit_hash in reversed_key_vuln.keys():
        if commit_hash in cwe_id_data:
            for cwe_id in cwe_id_data[commit_hash]:
                cwe_id_count[cwe_id] += 1
    print('CWE ID distribution computed')
    with open(target_path / 'vuln_cwe_id_distribution.json', 'w') as target_file:
        json.dump(dict(cwe_id_count.most_common()), target_file, indent=4)
    processed_bugs = defaultdict(list)
    for commit_hash, data in bug_metadata.items():
        project = data['metadata']['repo']
        user = data['metadata']['user']
        processed_bugs[str((user, project))].append(commit_hash)
    with open(target_path / 'processed_bugs.json', 'w') as target_file:
        json.dump(processed_bugs, target_file, indent=4)
    processed_sec_bugs = defaultdict(list)
    for commit_hash, project_tuple in reversed_key_vuln.items():
        project_tuple = ast.literal_eval(project_tuple)
        processed_sec_bugs[str(project_tuple)].append(commit_hash)
    with open(target_path / 'processed_sec_bugs.json', 'w') as target_file:
        json.dump(processed_sec_bugs, target_file, indent=4)


if __name__ == '__main__':
    from utils import run
    run(main)

