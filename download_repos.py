#!/home/avilash/anaconda3/envs/patchsum/bin/python
import ast
import json
import os
from os.path import exists
import shutil
import subprocess
from collections import defaultdict
from git import Repo, GitCommandError
from nltk.stem.snowball import SnowballStemmer
from pathlib import Path
from tqdm import tqdm
from typing import Optional, Tuple
from utils.util import key_to_str

os.environ['GIT_ASKPASS'] = 'echo'
os.environ['GIT_TERMINAL_PROMPT'] = '0'
stemmer = SnowballStemmer('english')

def git_run(command: str, directory=None):
    subprocess.run(command, shell=True, check=True, cwd=directory)

def get_dir_size(path: str | Path) -> int:
    if not Path(path).exists():
        return -1
    out = subprocess.check_output(["du", "-sb", str(path)])
    return int(out.split()[0])

def get_human_readable_dir_size(path: str | Path) -> str:
    if not Path(path).exists():
        return f'{path} does not exist'
    out = subprocess.check_output(['du', '-h', str(path)])
    return out.decode().split()[0]

def clone_or_update(repo_url, repo_dir: Path):
    clone_cmd = f"git clone --no-tags --filter=blob:none {repo_url} {repo_dir}"
    if not repo_dir.exists():
        print(f'Cloning {repo_url} into {repo_dir}...')
        try:
            git_run(clone_cmd)
            # Repo.clone_from(repo_url, repo_dir)
        except subprocess.CalledProcessError as e:
            msg = str(e)
            print(msg)
            return
    else:
        print(f'Fetching updates from remote...')
        try:
            git_run("git fetch origin --prune", str(repo_dir))
        except subprocess.CalledProcessError:
            print("Fetch failed, deleting repo and recloning...")
            shutil.rmtree(repo_dir, ignore_errors=True)
            try:
                git_run(f"git clone --no-tags --filter=blob:none {repo_url} {repo_dir}")
            except subprocess.CalledProcessError as e:
                msg = str(e)
                print(msg)
                raise
        # repo = Repo(repo_dir)
        # repo.remotes.origin.fetch()

def delete_repo(repo_dir: Path) -> None:
    if os.path.exists(repo_dir):
        shutil.rmtree(repo_dir)

def normalize(message):
    tokens = message.split()
    return [stemmer.stem(t).lower() for t in tokens if t.isalnum()]

def perform_analysis(repo_dir, metadata, year_range) -> Tuple[Optional[dict], dict]:
    """ year_range is exclusive on the right end and inclusive on the left end """
    if not os.path.exists(repo_dir):
        print(f'Skipping {repo_dir}')
        return dict(), dict()
    else:
        print(f'{repo_dir} exists')
    print(f'Analyzing {repo_dir}')
    repo = Repo(repo_dir)
    default_branch = repo.head.reference.name
    print(f'Default branch: {default_branch}')
    tracked_files = len(repo.index.entries)
    print(f'Tracked files: {tracked_files}')
    if not tracked_files:
        return dict(), dict()
    commits = 0
    bug_keywords = ['error', 'bug', 'fix', 'bugfix', 'issue', 'mistake', 'incorrect', 'fault', 'defect', 'flaw', 'type']
    bug_stems = {stemmer.stem(keyword) for keyword in bug_keywords}
    buggy_commits = set()
    unlabeled_commits = set()
    result = defaultdict(dict)
    start_year, end_year = year_range
    with tqdm(repo.iter_commits(default_branch)) as pbar:
        for commit in pbar:
            commit_year = commit.committed_datetime.year
            if not (start_year <= commit_year < end_year):
                continue
            message = normalize(commit.message)
            bug_stems_found = {stem for stem in message if stem in bug_stems}
            if len(bug_stems_found) > 2:
                commit_hash = commit.hexsha
                buggy_commits.add(commit_hash)
                result[commit_hash]['hash'] = commit.hexsha
                result[commit_hash]['message'] = commit.message
                result[commit_hash]['bug_stems'] = list(bug_stems_found)
                result[commit_hash]['num_bug_stems'] = len(bug_stems_found)
                result[commit_hash]['metadata'] = metadata.copy()
                result[commit_hash]['metadata']['url'] = metadata['url'].format(commit.hexsha)
                # print(commit.hexsha)
                pbar.set_postfix({'Buggy commits:': len(buggy_commits)})
            else:
                unlabeled_commits.add(commit.hexsha)
            commits += 1
            pass
    print(f'Working commits: {commits}')
    print(f'Buggy commits: {len(buggy_commits)}')
    del repo
    return result, unlabeled_commits

def main(year_range=[2025, 2026], 
         target_filepath='~/documents/git/patchsum/cves'):
    print(year_range)
    target_path = os.path.expanduser(os.path.expandvars(target_filepath))
    target_path = Path(target_path)
    # for filename in os.listdir(target_path):
        # print(filename)
    with open(target_path / 'major_projects.json', 'r') as target_file:
        major_projects = json.load(target_file)
    projects_above_threshold = 0
    threshold = 0
    (target_path / 'downloads').mkdir(parents=True, exist_ok=True)
    print(f'{target_path / "downloads"} exists!')
    output_related = defaultdict(list)
    output_analyses = dict()
    output_unlabeled = defaultdict(list)
    try:
        for project, related_commits in major_projects.items():
            user, repo = ast.literal_eval(project)
            # print(user, repo, related_commits)
            if related_commits > threshold:
                projects_above_threshold += 1
            else:
                continue
            # if user != 'wp-plugins' or 'sagepay' not in repo:
            #     continue
            repo_url = f'https://github.com/{user}/{repo}.git'
            repo_dir = target_path / 'downloads' / user / repo
            print(f'Writing {repo_url} to {repo_dir}')
            try:
                clone_or_update(repo_url, repo_dir)
                commit_analysis, unlabeled_commits = perform_analysis(repo_dir, {
                    'user': user,
                    'repo': repo,
                    'url': f'https://api.github.com/repos/{user}/{repo}/commits/{{}}'
                }, year_range)
                if commit_analysis:
                    for commit_hash in commit_analysis.keys():
                        output_related[(user, repo)].append(commit_hash)
                        output_analyses[commit_hash] = commit_analysis[commit_hash]
                output_unlabeled[(user, repo)].extend(unlabeled_commits)
                print(f'Unlabeled commits: {len(unlabeled_commits)}')
            finally:
                # it will take too long to re-download the linux repo every time
                byte_size = get_dir_size(repo_dir)
                print(f'byte directory size: {byte_size}')
                print(f'directory size: {get_human_readable_dir_size(repo_dir)}')
                if byte_size < 5*1048576: # keep larger repos
                    delete_repo(target_path / 'downloads' / user)
    finally:
        with open(target_path / 'related_buggy_commits.json', 'w') as target_file:
            json.dump(key_to_str(output_related), target_file, indent=4, sort_keys=True)
        with open(target_path / 'unlabeled_commits.json', 'w') as target_file:
            json.dump(key_to_str(output_unlabeled), target_file, indent=4, sort_keys=True)
        with open(target_path / 'buggy_commit_metadata.json', 'w') as target_file:
            json.dump(key_to_str(output_analyses), target_file, indent=4, sort_keys=True)
        print(f'Scanned {len(major_projects)} projects')
        print(f'{projects_above_threshold} projects had more than {threshold} CVE related commits')


if __name__ == '__main__':
    from utils import run
    run(main)
