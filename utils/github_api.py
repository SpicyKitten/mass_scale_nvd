import base64
import json
import shutil
from datetime import datetime
from pathlib import Path
from uuid import uuid4
import myconfig
import os
import re
import requests
import time

from constants import commit_files_base_path, c_language_extensions
from placeholder import _ALL, _MISSING, _NO_FILE
from typing import cast
from utils.util import lookup, extract_components, UnsupportedOperation, get_structure


def main():
    raise UnsupportedOperation()


def convert_url(commit_url):
    pattern = r"https://github\.com/(?P<owner>[^/]+)/(?P<repo>[^/]+)/commit/(?P<sha>[a-f0-9]+|HEAD)(.patch)?"
    match = re.match(pattern, commit_url)
    if match:
        owner = match.group("owner")
        repo = match.group("repo")
        commit_hash = match.group("sha")
        return f"https://api.github.com/repos/{owner}/{repo}/commits/{commit_hash}"
    else:
        return None


def fetch_file_text(components, filename, commit_hash, access_token, valid_extensions):
    if valid_extensions and not any([filename.endswith(extension) for extension in valid_extensions]):
        return _NO_FILE
    api_url = 'https://api.github.com/repos/{}/{}/contents/{}?ref={}'
    api_url = api_url.format(components['owner'], components['repository'], filename, commit_hash)
    while True:
        response = requests.get(api_url, headers={
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/vnd.github.raw+json"
        })
        if response.status_code == 401:
            import logging
            logging.log(logging.WARN, 'Very likely that the Personal Access Token needs to be regenerated!')
            exit()
        if response.status_code != 200:
            print(f'Got response code: {response.status_code}')
            time.sleep(60 * 5)  # 5 minutes
        else:
            break
    return {'filename': filename, 'contents': response.text}


def extract_files(cve_ids, commit_urls, valid_extensions=None):
    print(f"Hello, {os.path.basename(__file__)}")
    github_api_access_token = myconfig.get(str, 'github.api_access_token')
    result = []
    skipped_commits = []

    def no_result(cve_id, commit_url):  # noqa
        return {"cve id": cve_id, "commit": commit_url, "files": {"before": [], "after": []}}

    for cve_id, commit_url in zip(cve_ids, commit_urls):
        print(f'commit url: {commit_url}')
        components = extract_components('{_}//{_}/{owner}/{repository}/commit/{hash}.patch{?}', commit_url)
        print(f'Extracted components: {components}')
        api_url = convert_url(commit_url)
        if not api_url:
            result.append(no_result(cve_id, commit_url))
            continue
        while True:
            print(f'API URL: {api_url}')
            response = requests.get(api_url, headers={
                "Authorization": f"Bearer {github_api_access_token}",
                "Accept": "application/vnd.github+json"
            })
            if response.status_code == 401:
                import logging
                logging.log(logging.WARN, 'Very likely that the Personal Access Token needs to be regenerated!')
                exit()
            if response.status_code != 200:
                print(f'Got response code: {response.status_code}')
                time.sleep(60 * 5)  # 5 minutes
            else:
                break
                # raise RuntimeError('No response from GitHub!')
            # result.append(no_result(cve_id, commit_url))
            # continue
        commit_info = response.json()
        # print('Got commit info: {commit_info}')
        previous_commit_hash = lookup(commit_info, ['parents', _ALL, 'sha'])
        # if previous_commit_hash is _MISSING:
        #     continue
        previous_commit_hash = cast(list, previous_commit_hash)
        if previous_commit_hash is not _MISSING and len(previous_commit_hash) > 1:
            print("Skipping file because it has multiple parents (i.e., merge commit)")
            skipped_commits.append(components['hash'])
            continue
        if previous_commit_hash is not _MISSING and len(previous_commit_hash) != 0:
            [previous_commit_hash] = previous_commit_hash
        else:
            previous_commit_hash = _MISSING
        if previous_commit_hash is _MISSING:
            previous_commit_hash = components['hash']
        commit_hash = components['hash']
        print(f'Previous commit hash: {previous_commit_hash}, current commit hash: {commit_hash}')
        files_data = lookup(commit_info, ['files', _ALL, {'sha', 'filename', 'status', 'previous_filename'}])
        if files_data is _MISSING:
            continue
        files_data = cast(list, files_data)
        # print(files_data)
        file_pairs = {"before": [], "after": []}
        for file_info in files_data:
            token = github_api_access_token
            # if file_info['status'] not in ['removed']:
            #     continue
            if file_info['status'] == 'modified':
                for key, hash in {"before": previous_commit_hash, "after": commit_hash}.items():  # noqa
                    file_pairs[key].append(
                        fetch_file_text(components, file_info['filename'], hash, token, valid_extensions))
            elif file_info['status'] == 'removed':
                for key, hash in {"before": previous_commit_hash}.items():  # noqa
                    file_pairs[key].append(
                        fetch_file_text(components, file_info['filename'], hash, token, valid_extensions))
                file_pairs['after'].append(_NO_FILE)
            elif file_info['status'] == 'added':
                for key, hash in {"after": commit_hash}.items():  # noqa
                    file_pairs[key].append(
                        fetch_file_text(components, file_info['filename'], hash, token, valid_extensions))
                file_pairs['before'].append(_NO_FILE)
            elif file_info['status'] == 'renamed':
                file_pairs['before'].append(
                    fetch_file_text(components, file_info['previous_filename'], previous_commit_hash, token,
                                    valid_extensions))
                file_pairs['after'].append(
                    fetch_file_text(components, file_info['filename'], commit_hash, token, valid_extensions))
            else:
                print(file_info)
                raise NotImplementedError(f'Unsupported status: {file_info["status"]}')
            print('sha =', file_info['sha'])
        if not len(file_pairs['before']) and not len(file_pairs['after']):
            continue
        result.append({"cve id": cve_id, "commit": commit_url, "files": file_pairs})
    return result, skipped_commits


def save_files(cve_ids, commit_urls, clear=False):
    output_base_dir = Path(commit_files_base_path)
    output_base_dir.mkdir(exist_ok=True)
    print(f"Hello, {os.path.basename(__file__)}")
    extracted_files, skipped_commits = extract_files(cve_ids, commit_urls, c_language_extensions)
    for commit_data in extracted_files:
        print(f'commit data: {get_structure(commit_data)}')
        commit_cve_id = commit_data['cve id']
        commit_url = commit_data['commit']
        commit_files = commit_data['files']
        files_before = commit_files['before']
        files_after = commit_files['after']
        commit_hash = extract_components(pattern='{_}/commit/{hash}/{_}', url=commit_url, strict=False)['hash']
        if not all(c in '0123456789abcdef' for c in commit_hash.lower()):
           print(f'Commit hash {commit_hash} is not a hexadecimal string!')
           continue
        print(f"commit hash: {commit_hash}")
        commit_dir = output_base_dir / commit_hash
        if clear and commit_dir.exists() and commit_dir.is_dir():
            shutil.rmtree(commit_dir)
        commit_dir.mkdir(parents=True, exist_ok=True)
        before_dir = commit_dir / 'before'
        after_dir = commit_dir / 'after'
        metadata = []
        for file_before, file_after in zip(files_before, files_after):
            file_data = { 'cve id': commit_cve_id, 'commit url': commit_url }
            if file_before:
                filename_before = Path(file_before['filename'])
                extension_before = ''.join(filename_before.suffixes)
                if any([extension_before.endswith(extension) for extension in c_language_extensions]):
                    file_contents_before = file_before['contents']
                    filepath_before: Path = before_dir / f'{uuid4()}{extension_before}'
                    print(f'Filepath before: {filepath_before}')
                    filepath_before.parent.mkdir(parents=True, exist_ok=True)
                    filepath_before.write_text(file_contents_before, encoding='utf-8')
                    file_data['filename_before'] = str(filename_before)
                    file_data['filepath_before'] = str(filepath_before)
                else:
                    file_before = _NO_FILE
            if file_after:
                filename_after = Path(file_after['filename'])
                extension_after = ''.join(filename_after.suffixes)
                if any([extension_after.endswith(extension) for extension in c_language_extensions]):
                    file_contents_after = file_after['contents']
                    filepath_after: Path = after_dir / f'{uuid4()}{extension_after}'
                    print(f'Filepath after: {filepath_after}')
                    filepath_after.parent.mkdir(parents=True, exist_ok=True)
                    filepath_after.write_text(file_contents_after, encoding='utf-8')
                    file_data['filename_after'] = str(filename_after)
                    file_data['filepath_after'] = str(filepath_after)
                else:
                    file_after = _NO_FILE
            if file_before or file_after:
                metadata.append(file_data)
        metadata_path = commit_dir / 'metadata.json'
        with metadata_path.open('w', encoding='utf-8') as metadata_file:
            json.dump({'metadata': metadata, 'timestamp': datetime.now().isoformat()}, metadata_file, indent = 2)
    return extracted_files, skipped_commits


def save_repo(cve_ids, commit_urls, output_path, clear=False):
    output_root = Path(output_path)
    print(f"Hello, {os.path.basename(__file__)}")
    extracted_files, skipped_commits = extract_files(cve_ids, commit_urls)
    for commit_data in extracted_files:
        print(f'commit data: {get_structure(commit_data)}')
        commit_cve_id = commit_data['cve id']
        commit_url = commit_data['commit']
        commit_files = commit_data['files']
        files_after = commit_files['after']
        commit_hash = extract_components(pattern='{_}/commit/{hash}/{_}', url=commit_url, strict=False)['hash']
        if not all(c in '0123456789abcdef' for c in commit_hash.lower()) and commit_hash != 'HEAD':
            print(f'Commit hash {commit_hash} is not a hexadecimal string!')
            continue
        print(f"commit hash: {commit_hash}")
        commit_dir = output_root
        if clear and output_root.exists() and commit_dir.is_dir():
            shutil.rmtree(commit_dir)
        commit_dir.mkdir(parents=True, exist_ok=True)
        after_dir = commit_dir / 'after'
        metadata = []
        for file_after in files_after:
            file_data = {'cve id': commit_cve_id, 'commit url': commit_url}
            if file_after:
                filename_after = Path(file_after['filename'])
                extension_after = ''.join(filename_after.suffixes)
                file_contents_after = file_after['contents']
                filepath_after: Path = after_dir / f'{uuid4()}{extension_after}'
                print(f'Filepath after: {filepath_after}')
                filepath_after.parent.mkdir(parents=True, exist_ok=True)
                filepath_after.write_text(file_contents_after, encoding='utf-8')
                file_data['filename_after'] = str(filename_after)
                file_data['filepath_after'] = str(filepath_after)
                metadata.append(file_data)
        metadata_path = commit_dir / 'metadata.json'
        with metadata_path.open('w', encoding='utf-8') as metadata_file:
            json.dump({'metadata': metadata, 'timestamp': datetime.now().isoformat()}, metadata_file, indent=2)
    return extracted_files, skipped_commits


def await_response(url_name, url):
    github_api_access_token = myconfig.get(str, 'github.api_access_token')
    while True:
        print(f'{url_name} URL: {url}')
        response = requests.get(url, headers={
            "Authorization": f"Bearer {github_api_access_token}",
            "Accept": "application/vnd.github+json"
        })
        if response.status_code == 401:
            import logging
            logging.log(logging.WARN, 'Very likely that the Personal Access Token needs to be regenerated!')
            exit()
        if response.status_code == 409:
            print(f'Got response code 409, repository is likely empty!')
            return _MISSING
        if response.status_code != 200:
            print(f'Got response code: {response.status_code}')
            time.sleep(60 * 5)  # 5 minutes
        else:
            break
    return response


def save_tree_helper(output_root: Path, files: list, commit_cve_id: str, commit_url: str) -> list:
    output_path = output_root / 'tree'
    metadata = []

    for file in files:
        if not file or 'contents' not in file:
            continue

        filename = Path(file['filename'])
        extension = ''.join(filename.suffixes)
        contents = file['contents']

        filepath: Path = output_path / f"{uuid4()}{extension}"
        print(f'Filepath: {filepath}')
        filepath.parent.mkdir(parents=True, exist_ok=True)
        filepath.write_text(contents, encoding='utf-8')

        file_data = {
            'cve id': commit_cve_id,
            'commit url': commit_url,
            'filename': str(filename),
            'filepath': str(filepath)
        }
        metadata.append(file_data)
    metadata_path = output_root / 'metadata.json'
    with metadata_path.open('w', encoding='utf-8') as metadata_file:
        json.dump({'metadata': metadata, 'timestamp': datetime.now().isoformat()},
                  metadata_file, indent=2)

    return metadata


def save_trees(cve_ids, commit_urls, output_path, valid_extensions=None, clear=False):
    print(f"Hello, {os.path.basename(__file__)}")
    github_api_access_token = myconfig.get(str, 'github.api_access_token')
    result = []
    skipped_commits = []

    def no_result(cve_id, commit_url):  # noqa
        return {"cve id": cve_id, "commit": commit_url, "files": {"before": [], "after": []}}

    for cve_id, commit_url in zip(cve_ids, commit_urls):
        print(f'commit url: {commit_url}')
        components = extract_components('{_}//{_}/{owner}/{repository}/commit/{hash}.patch{?}', commit_url)
        print(f'Extracted components: {components}')
        api_url = convert_url(commit_url)
        if not api_url:
            result.append(no_result(cve_id, commit_url))
            continue
                # raise RuntimeError('No response from GitHub!')
            # result.append(no_result(cve_id, commit_url))
            # continue
        response = await_response('API', api_url)
        if response is _MISSING:
            result.append(no_result(cve_id, commit_url))
            continue
        commit_info = response.json()
        # print('Got commit info: {commit_info}')
        tree_url = lookup(commit_info, ['commit', 'tree', 'url'])
        assert tree_url is not _MISSING
        print(f'Tree URL: {tree_url}')
        # [tree_url] = tree_url
        response = await_response('Tree', tree_url)
        if response is _MISSING:
            result.append(no_result(cve_id, commit_url))
            continue
        tree_info = response.json()
        print(f'Tree: {tree_info}')
        # if previous_commit_hash is _MISSING:
        #     continue
        files_data = lookup(tree_info, ['tree', _ALL, {'path', 'sha', 'url'}])
        if files_data is _MISSING:
            continue
        if clear and output_path.exists() and output_path.is_dir():
            shutil.rmtree(output_path)
        output_path.mkdir(parents=True, exist_ok=True)
        files_data = cast(list, files_data)
        # print(files_data)
        files = []
        for file_info in files_data:
            print(f'File info: {file_info}')
            file_url = lookup(file_info, ['url'])
            if file_url is _MISSING:
                continue
            response = await_response('File', file_url)
            file_response = response.json()
            file_data = lookup(file_response, ['content'])
            if file_data is not _MISSING:
                decoded_contents = base64.b64decode(file_data).decode('utf-8', errors='ignore')
                files.append({
                    'filename': file_info['path'],
                    'contents': decoded_contents
                })
                # print(f'contents: {decoded_contents}')
                print('sha =', file_info['sha'])
        metadata = save_tree_helper(output_path, files, cve_id, commit_url)
        result.append({"cve id": cve_id, "commit": commit_url, "files": files, 'metadata': metadata})
    return result, skipped_commits


if __name__ == '__main__':
    main()
