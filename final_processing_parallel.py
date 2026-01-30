#!/home/avilash/anaconda3/envs/patchsum/bin/python
import ast
import json
import os
import shutil
import subprocess
import time
from collections import defaultdict, Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from git import Repo, GitCommandError, GitError, ODBError
from nltk.stem.snowball import SnowballStemmer
from os.path import exists
from pathlib import Path
from placeholder import _FAILED
from tqdm import tqdm
from typing import Optional
from utils.util import key_to_str, lookup

os.environ['GIT_ASKPASS'] = 'echo'
os.environ['GIT_TERMINAL_PROMPT'] = '0'
stemmer = SnowballStemmer('english')


def git_run(command: str, directory=None):
    subprocess.run(command, shell=True, check=True, cwd=directory)


def get_dir_size(path: str | Path) -> int:
    if not Path(path).exists():
        return -1
    print(f'{path} exists, getting size')
    try:
        out = subprocess.check_output(["du", "-sb", str(path)])
        return int(out.split()[0])
    except subprocess.CalledProcessError as e:
        raise
    #     msg = str(e)
    #     print(msg)
    #     return -1


def get_human_readable_dir_size(path: str | Path) -> str:
    if not Path(path).exists():
        return f'{path} does not exist'
    try:
        out = subprocess.check_output(['du', '-h', str(path)])
        return out.decode().split()[0]
    except subprocess.CalledProcessError as e:
        msg = str(e)
        print(msg)
        return -1


def clone_or_update(repo_url, repo_dir: Path):
    clone_cmd = f"git clone --no-tags {repo_url} {repo_dir}"
    if not repo_dir.exists():
        print(f'Cloning {repo_url} into {repo_dir}...')
        attempts = [1, 5, 10, 20, 40, _FAILED]
        for delay in attempts:
            try:
                git_run(clone_cmd)
                break
                # Repo.clone_from(repo_url, repo_dir)
            except subprocess.CalledProcessError as e:
                if delay is _FAILED:
                    msg = str(e)
                    print(msg)
                    return
                print(f'Clone failed, backing off for {delay} minutes for repo {repo_url}')
                delete_repo(repo_dir)
                time.sleep(delay * 60)

    else:
        print(f'Fetching updates from remote...')
        origin = None
        try:
            repo = Repo(repo_dir)
            origin = repo.remotes.origin
            print(f'Origin: {origin.name}')
        except GitError as e:
            repo = None
            print('Encountered invalid git repository')
            msg = str(e)
            print(msg)
        finally:
            del repo
        if not origin:
            print('Origin not found for {repo_url}')
            return
        try:
            attempts = [1, 5, 10, 20, 40, _FAILED]
            for delay in attempts:
                try:
                    git_run(f'git fetch {origin.name} --prune', str(repo_dir))
                    break
                except subprocess.CalledProcessError:
                    if delay is _FAILED:
                        raise
                    print(f'Fetch failed, backing off for {delay} minutes for repo {repo_url}')
                    time.sleep(delay * 60)
        except subprocess.CalledProcessError:
            print(f'Fetch failed, deleting repo {repo_url} and recloning...')
            shutil.rmtree(repo_dir, ignore_errors=True)
            try:
                # git_run(f"git clone --no-tags --filter=blob:none {repo_url} {repo_dir}")
                git_run(clone_cmd)
            except subprocess.CalledProcessError as e:
                msg = str(e)
                print(msg)
                raise
        # repo = Repo(repo_dir)
        # repo.remotes.origin.fetch()


def delete_repo(repo_dir: Path) -> None:
    print(f'deleting repo: {repo_dir}')
    if os.path.exists(repo_dir):
        shutil.rmtree(repo_dir, ignore_errors=True)


def normalize(message):
    tokens = message.split()
    return [stemmer.stem(t).lower() for t in tokens if t.isalnum()]


def perform_analysis(repo_dir, metadata, year_range) -> Optional[dict]:
    """ year_range is exclusive on the right end and inclusive on the left end """
    if not os.path.exists(repo_dir):
        print(f'Skipping {repo_dir}')
        return dict()
    else:
        print(f'{repo_dir} exists')
    print(f'Analyzing {repo_dir}')
    try:
        repo = Repo(repo_dir)
    except GitError as e:
        msg = str(e)
        print(msg)
        return dict()
    default_branch = repo.head.reference.name
    print(f'Default branch: {default_branch}')
    tracked_files = len(repo.index.entries)
    print(f'Tracked files: {tracked_files}')
    if not tracked_files:
        return dict()
    commit_hash = metadata['hash']
    commit = None
    try:
        commit = repo.commit(commit_hash)
    except (GitError, ODBError, ValueError) as e:
        msg = str(e)
        print(msg)
        return dict()
    commit_year = commit.committed_datetime.year
    result = dict()
    start_year, end_year = year_range
    if not (start_year <= commit_year < end_year):
        return dict()
    insertions, deletions, lines, files = lookup(commit.stats.total, [['insertions', 'deletions', 'lines', 'files']])
    result['insertions'] = insertions
    result['deletions'] = deletions

    result['lines'] = lines
    result['files'] = files
    result['parents'] = len(commit.parents)
    result['parent_insertions'] = 0
    result['parent_deletions'] = 0
    result['parent_lines'] = 0
    result['parent_files'] = 0
    result['message'] = commit.message
    for parent in commit.parents:
        insertions, deletions, lines, files = lookup(parent.stats.total,
                                                     [['insertions', 'deletions', 'lines', 'files']])
        result['parent_insertions'] += insertions
        result['parent_deletions'] += deletions
        result['parent_lines'] += lines
        result['parent_files'] += files
    diff_counter = Counter()
    for _, change_data in commit.stats.files.items():
        diff_counter[change_data['change_type']] += 1
    result['diff'] = diff_counter
    result['project'] = f'{metadata["user"]}/{metadata["repo"]}'
    result['link'] = f'https://www.github.com/{result["project"]}/commit/{commit_hash}'
    # print(commit.author)
    # print(commit.message.strip())
    # print(commit.stats.total)
    # print(commit.stats.files)
    # print(insertions, deletions, lines, files)
    # exit()
    del repo
    print(f'Processed commit {metadata['user']}/{metadata['repo']}/{commit_hash[:8]}')
    return result


def analyze_commit_wrapper(args):
    repo_dir, metadata, year_range = args
    return metadata['hash'], perform_analysis(repo_dir, metadata, year_range)


def process_project(args):
    (project, related_commits, bug_type, target_path, year_range) = args
    user, repo = ast.literal_eval(project)

    # if f'{user}/{repo}' not in ['wp-plugins/sagepay', 'WPChill/modula-lite',
    #                            'webmin/authentic-theme', 'ruby/rexml', 'torvalds/linux']:
    #     return project, [], {}, -1

    repo_url = f'https://github.com/{user}/{repo}.git'
    repo_dir = target_path / 'downloads' / user / repo

    output_related = []
    output_analyses = {}
    output_messages = {}
    try:
        clone_or_update(repo_url, repo_dir)
        commit_tasks = [
            (repo_dir, {
                'user': user, 
                'repo': repo, 
                'hash': commit_hash,
                'url': f'https://api.github.com/repos/{user}/{repo}/commits/{commit_hash}'
            }, year_range)
            for commit_hash in related_commits
        ]
        with ProcessPoolExecutor(max_workers=min(len(commit_tasks), os.cpu_count())) as commit_executor:
            futures = {commit_executor.submit(analyze_commit_wrapper, t): t for t in commit_tasks}
            for future in as_completed(futures):
                commit_hash, analysis = future.result()
                if analysis:
                    output_related.append(commit_hash)
                    output_messages[commit_hash] = analysis['message']
                    del analysis['message']
                    output_analyses[commit_hash] = analysis
        # for commit_hash in related_commits:
        #     analysis = perform_analysis(
        #         repo_dir,
        #         {
        #             'user': user,
        #             'repo': repo,
        #             'hash': commit_hash,
        #             'url': f'https://api.github.com/repos/{user}/{repo}/commits/{commit_hash}'
        #         },
        #         year_range
        #     )
        #     if analysis:
        #         output_related.append(commit_hash)
        #         output_analyses[commit_hash] = analysis
    finally:
        byte_size = get_dir_size(repo_dir)
        print(f'Repo {user}/{repo} of size {byte_size}')
        if 0 <= byte_size < 20 * (1024 ** 3):
            print(f'Deleting repo {user}/{repo}')
            delete_repo(target_path / 'downloads' / user / repo)

    return project, output_related, output_analyses, output_messages, byte_size


def main(year_range=[1999, 2026],
         target_filepath='~/documents/git/patchsum/cves'):
    print(year_range)
    target_path = os.path.expanduser(os.path.expandvars(target_filepath))
    target_path = Path(target_path)
    # for filename in os.listdir(target_path):
    # print(filename)
    bug_types = ['bugs', 'sec_bugs']
    (target_path / 'downloads').mkdir(parents=True, exist_ok=True)
    print(f'{target_path / "downloads"} exists!')
    repo_sizes = dict()
    start_time = time.perf_counter()
    for bug_type in bug_types:
        repo_sizes[bug_type] = dict()
        print(bug_type)
        with open(target_path / f'processed_{bug_type}.json', 'r') as target_file:
            bug_data = json.load(target_file)
        merged = defaultdict(list)
        for key, value in bug_data.items():
            merged[key.lower()].extend(value)
        bug_data = dict(merged)
        print(len(bug_data))
        output_related = defaultdict(list)
        output_analyses = {}
        output_messages = {}
        repo_sizes[bug_type] = {}
        projects = set()
        try:
            tasks = []
            for project, related_commits in bug_data.items():
                if project.lower() in projects:
                    raise AssertionError(f'Duplicate project detected: {project}')
                else:
                    projects.add(project.lower())
                tasks.append((project, related_commits, bug_type, target_path, year_range))

            print(f"Launching {len(tasks)} parallel project jobs...")

            with ProcessPoolExecutor(max_workers=os.cpu_count()) as executor:
                futures = {executor.submit(process_project, t): t for t in tasks}

                for future in tqdm(as_completed(futures), total=len(futures), desc=f"{bug_type} projects"):
                    project, related, analyses, messages, size = future.result()
                    if related:
                        output_related[project].extend(related)
                    for commit_hash, analysis in analyses.items():
                        output_analyses[commit_hash] = analysis
                    for commit_hash, message in messages.items():
                        output_messages[commit_hash] = message
                    repo_sizes[bug_type][project] = size
        finally:
            with open(target_path / f'{bug_type}_repo_sizes.json', 'w') as target_file:
                json.dump(key_to_str(repo_sizes), target_file, indent=4, sort_keys=True)
            with open(target_path / f'{bug_type}_relations.json', 'w') as target_file:
                json.dump(key_to_str(output_related), target_file, indent=4, sort_keys=True)
            with open(target_path / f'{bug_type}_analysis.json', 'w') as target_file:
                json.dump(key_to_str(output_analyses), target_file, indent=4, sort_keys=True)
            with open(target_path / f'{bug_type}_messages.json', 'w') as target_file:
                json.dump(key_to_str(output_messages), target_file, indent=4, sort_keys=True)
    end_time = time.perf_counter()
    elapsed_seconds = end_time - start_time    
    print(f"Elapsed time: {elapsed_seconds:.2f} seconds")


if __name__ == '__main__':
    from utils import run
    run(main)

