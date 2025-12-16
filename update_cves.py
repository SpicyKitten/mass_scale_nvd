#!/home/avilash/anaconda3/envs/patchsum/bin/python
import json
import os
import re

from collections import Counter, defaultdict
from pathlib import Path
from placeholder import _ALL, _MISSING, _KEYS, _VALUES, _FLAT, _PRESENT
from pprint import pprint
from utils.util import flatten, get_structure, hello, extract_components, lookup, key_to_str


def main(base_path='~/documents/git/cvelistV5',
         year_range=[2025, 2026],
         target_filepath='~/documents/git/patchsum/cves'):
    """
    base_path: root of cloned CVE repository
    """
    hello()
    print(f'Base path: {base_path}')
    print(f'Present working directory: {os.getcwd()}')
    base_path = os.path.expanduser(os.path.expandvars(base_path))
    base_path = Path(base_path)
    target_path = os.path.expanduser(os.path.expandvars(target_filepath))
    target_path = Path(target_path)
    if not target_path.exists():
        target_path.mkdir(exist_ok=True, parents=True)
    print(f'Target path: {os.path.abspath(target_path)}')
    valid_years = list(map(str, range(*year_range))) if year_range else None
    print(f'Valid years: {valid_years or "unspecified"}')
    processed = 0
    skip_reasons = Counter()
    reference_domains = Counter()
    major_projects = Counter()
    cwe_ids = defaultdict(set)
    related_commits = defaultdict(set)
    for root, dirs, files in os.walk(base_path):
        for filename in files:
            if filename.lower().endswith('.json') and str(root) != str(base_path) and (not valid_years or any([year in str(root) for year in valid_years])):
                filepath = Path(root) / filename
                _, cve = str(filepath).rsplit('/', 1)
                cve = cve.rstrip('.json')
                # print(f'CVE: {cve}, {filepath}')
                assert filepath.exists()
                with open(filepath) as cve_file:
                    cve_json = json.load(cve_file)
                # print(get_structure(cve_json))
                state = lookup(cve_json, ['cveMetadata', 'state'])
                if state == 'REJECTED':
                    skip_reasons['rejected state'] += 1
                    continue
                cna, adp = lookup(cve_json, ['containers', ['cna', 'adp'], ])
                cweIds = lookup(cna, ['problemTypes', _PRESENT, 'descriptions', _PRESENT, 'cweId'])
                cweIds = flatten(cweIds) if cweIds else []
                cna = lookup(cna, ['references', _PRESENT, 'url'])
                if cna is _MISSING:
                    # print('CNA _MISSING')
                    # print(cve)
                    skip_reasons['CNA data missing'] += 1
                    continue
                if adp is _MISSING:
                    # print('ADP _MISSING')
                    # print(cve)
                    skip_reasons['ADP data missing'] += 1
                    continue
                adp = flatten(lookup(adp, [_PRESENT, 'references', _PRESENT, 'url']))
                references = list(set(cna + adp))
                if _MISSING in references:
                    print('references:', references)
                    print('cve:', cve)
                    print('adp:', adp)
                    print('references:',lookup(cve_json, ['containers', 'cna', 'references', _ALL, 'url']))
                    print(adp)
                    raise AssertionError('reference URLs should never be _MISSING!')
                    # exit()
                # exit()
                # print(f'CVE{cve["cve"]}')
                for url in references:
                    try:
                        components = extract_components('http{}s{?}://{domain_name}/{repository_info}', url, ignored=['', '_'])
                    except Exception as e:
                        print(f'Failed to parse URL: {url}')
                        continue
                    domain_name = components['domain_name']
                    if domain_name == 'github.com':
                        pattern = r"https://github\.com/(?P<owner>[^/]+)/(?P<repo>[^/]+)/commit/(?P<sha>[a-f0-9]+|HEAD)(.patch)?"
                        match = re.match(pattern, url)
                        if match:
                            owner = match.group("owner")
                            repo = match.group("repo")
                            commit_hash = match.group("sha")
                            for cwe_id in cweIds:
                                cwe_ids[commit_hash].add(cwe_id)
                            # print(url)
                            # print(owner, repo, commit_hash)
                            related_commits[(owner, repo)].add(commit_hash)
                            major_projects[(owner, repo)] += 1
                    reference_domains[domain_name] += 1
                processed += 1
                pass
                # print(f'Root: {root}')
                # print(f'Dirs: {dirs}')
                # print(f'Filename: {filename}')
        print(f'Finished processing {root}')
    related_commits = {
        key: list(value) for key, value in related_commits.items()
    }
    cwe_ids = {
        key: list(value) for key, value in cwe_ids.items()
    }
    print(f'Processed {processed} CVEs')
    print('Reasons CVEs were skipped:')
    pprint(skip_reasons)
    print('Reference domains:')
    pprint(reference_domains)
    print('Major projects:')
    pprint(major_projects)
    with open(target_path / 'reference_domains.json', 'w') as target_file:
        json.dump(reference_domains, target_file, indent=4, sort_keys=True)
    with open(target_path / 'major_projects.json', 'w') as target_file:
        json.dump(key_to_str(major_projects), target_file, indent=4, sort_keys=True)
    with open(target_path / 'related_vulnerable_commits.json', 'w') as target_file:
        json.dump(key_to_str(related_commits), target_file, indent=4, sort_keys=True)
    with open(target_path / 'hash_to_cwe_id.json', 'w') as target_file:
        json.dump(cwe_ids, target_file, indent=4, sort_keys=True)

if __name__ == '__main__':
    from utils import run
    run(main)
