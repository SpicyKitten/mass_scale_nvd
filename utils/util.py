# from io import UnsupportedOperation
import inspect
import itertools
import os
import re
import sys
import types

from collections import deque, namedtuple
from collections.abc import Iterable
from contextlib import contextmanager
from dataclasses import dataclass
from placeholder import Placeholder, _MISSING, _ALL, _FLAT, _KEYS, _VALUES, _PRESENT
from typing import Optional, Union, Iterator
from uuid import uuid4


JSON_TYPE = Union[str, int, float, bool, None, Placeholder, dict[str, 'JSON_TYPE'], list['JSON_TYPE'], set['JSON_TYPE']]


def lookup(mapping, keys: list | deque, default=_MISSING) -> JSON_TYPE:
    keys = deque(keys)
    current = mapping
    processed = deque()
    try:
        while keys:
            key = keys.popleft()
            processed.appendleft(key)
            if isinstance(current, list) and key in [_ALL, _PRESENT]:
                result = []
                for part in current:
                    lookup_result = lookup(part, keys, default)
                    if key is _ALL or lookup_result is not _MISSING:
                        result.append(lookup_result)
                return result
            elif isinstance(current, list) and key is _FLAT:
                result = []
                for part in current:
                    lookup_result = lookup(part, keys, default)
                    if isinstance(lookup_result, list):
                        for subpart in lookup_result:
                            result.append(subpart)
                    else:
                        raise AssertionError('Attempted to flatten a list with non-list contents!')
                return result
            elif isinstance(current, dict) and key is _KEYS:
                return [lookup(key, keys, default) for key, _ in current.items()]
            elif isinstance(current, dict) and key is _VALUES:
                return [lookup(value, keys, default) for _, value in current.items()]
            elif isinstance(current, dict) and key in [_ALL, _PRESENT]:
                result = {}
                for dict_key, value in current.items():
                    lookup_result = lookup(value, keys, default)
                    if key is _ALL or lookup_result is not _MISSING:
                        result[dict_key] = lookup_result
                return result
            elif isinstance(key, list):
                result = []
                for part in key:
                    keys.appendleft(part)
                    result.append(lookup(current, keys, default))
                    keys.popleft()
                return result
            elif isinstance(key, set):
                result = {}
                for part in key:
                    keys.appendleft(part)
                    result[part] = lookup(current, keys, default)
                    keys.popleft()
                return result
            elif isinstance(current, list) and isinstance(key, int) and 0 <= key < len(current):
                current = current[key]
            elif isinstance(current, dict) and key in current.keys():
                current = current[key]
            else:
                return default
        return current
    finally:
        keys.extendleft(processed)


def flatten(nested):
    return list(flatten_helper(nested))


def flatten_helper(xs):
    """ a generator that flattens an arbitrarily nested structure """
    for x in xs:
        if isinstance(x, Iterable) and not isinstance(x, (str, bytes)):
            yield from flatten(x)
        else:
            yield x


def extract_components(pattern: str, url: str, ignored: list = None, strict=True) -> dict[str, str]:
    if ignored is None:
        ignored = ['_']
    uuid = uuid4()

    @dataclass
    class Part:
        literal: Optional[str] = None
        group_name: Optional[str] = None

        def __repr__(self):  # noqa E306
            assert self.literal is None or self.group_name is None, \
                f"Invalid Part[literal={self.literal}, group_name={group_name}]!"
            if self.literal is None:
                return f'Group[{self.group_name}]'
            if self.group_name is None:
                return f'Literal[{self.literal}]'
            raise AssertionError('Literal value and group name cannot both be none!')
    def escape_braces(string: str) -> str:  # noqa: E306
        string = re.sub(r'{{', f'{{LBRACE-{uuid}}}', string)
        matches = list(re.finditer(r'}}', string))
        for match in reversed(matches):
            start, end = match.span()
            string = string[:start] + f'{{RBRACE-{uuid}}}' + string[end:]
        return string
    pattern = escape_braces(pattern)
    brace_counts = [pattern.count('{'), pattern.count('}')]
    if brace_counts[0] != brace_counts[1]:
        raise ValueError('Unmatched left/right braces in pattern string! '
                         'Check that all \'{\' / \'}\' are escaped properly')
    brace_patterns = {
        f'LBRACE-{uuid}': '{',
        f'RBRACE-{uuid}': '}',
    }
    def is_brace(segment):  # noqa: E306
        return any([f'{{{brace_pattern}}}' == segment for brace_pattern in brace_patterns])
    def is_group(segment: str | Part) -> bool:  # noqa: E306
        if isinstance(segment, Part):
            return segment.group_name is not None
        surrounded = segment.startswith('{') and segment.endswith('}')
        non_empty = bool(len(segment[1:-1]))
        if surrounded and not non_empty:
            return False # empty string literal
        # if surrounded and not non_empty:
        #     raise ValueError(f'Invalid group {segment}! '
        #                      f'Group names are not allowed to be empty '
        #                      f'(use _ as a placeholder to ignore a group)')
        return surrounded and non_empty and not is_brace(segment)

    pattern_parts = re.split(r'({[^}]*})', pattern)
    pattern_parts: list[str] = list(filter(lambda part: len(part), pattern_parts))  # noqa
    for index, part in enumerate(pattern_parts):
        if is_brace(part):
            pattern_parts[index] = brace_patterns[part[1:-1]]
    ignored.append('?')
    group_names = [part for part in pattern_parts if is_group(part) and part[1:-1] not in ignored]
    # print(f'Ignored groups: { {part for part in pattern_parts if is_group(part) and part[1:-1] in ignored} }')  # noqa: E201, E202
    if any([not len(group_name[1:-1]) for group_name in group_names]):
        raise ValueError('Group names are not allowed to be empty! (use _ as a placeholder to ignore a group)')

    pattern_parts: list[str | Part]
    for index, part in enumerate(pattern_parts):
        if part == '{}':
            pattern_parts[index] = Part(literal='')
            continue
        pattern_parts[index] = Part(group_name=part[1:-1]) if is_group(part) else Part(literal=part)
    pattern_parts: list[Part]

    def merged(parts: list[Part]) -> list[Part]:
        merged_parts = []
        buffer = []
        def shunt():  # noqa E306
            if buffer:
                merged_parts.append(Part(literal=''.join(buffer)))
                buffer.clear()
        for part in parts:  # noqa
            if part.literal is None:
                shunt()
                merged_parts.append(part)
            elif part.literal == '':
                shunt()
                buffer.append(part.literal)
                shunt()
            else:
                buffer.append(part.literal)
        shunt()
        return merged_parts
    pattern_parts: list[Part] = merged(pattern_parts)
    # print(f'Pattern parts: {pattern_parts}')
    if len(group_names) != len(set(group_names)):
        raise ValueError('Non-unique group names specified for pattern!')
    for part, next_part in itertools.pairwise(pattern_parts):
        if is_group(part) == is_group(next_part) and '' not in [part.literal, next_part.literal]:
            raise ValueError(f"Groups '{part}' and '{next_part}' are not properly separated!")
    i = 0
    remaining_url = url
    components = {}
    while i < len(pattern_parts):
        pattern = pattern_parts[i]
        assert pattern.group_name is not None or pattern.literal is not None
        group_name = pattern.group_name
        if not group_name:
            index = remaining_url.find(pattern.literal)
            if index != 0:
                next_group_name = pattern_parts[i + 1].group_name if i + 1 < len(pattern_parts) else None
                if next_group_name != '?':
                    raise ValueError(f'Input {remaining_url} does not start with {pattern}!')
                else:
                    i += 2
                    continue
            remaining_url = remaining_url[index + len(pattern.literal):]
            i += 1
        elif i + 1 == len(pattern_parts):
            components[group_name] = remaining_url
            i += 1
        else:
            next_pattern = pattern_parts[i + 1]
            index = remaining_url.find(next_pattern.literal)
            if index == -1:
                next_group_name = pattern_parts[i + 2].group_name if i + 2 < len(pattern_parts) else None
                if strict and next_group_name != '?':
                    raise ValueError(f'Input {remaining_url} does not contain {next_pattern}!')
                else:
                    if next_group_name:
                        components[next_group_name] = ''
                        del pattern_parts[i + 2]
                        del pattern_parts[i + 1]
                    elif i + 1 < len(pattern_parts):
                        del pattern_parts[i + 1]
                    continue
            components[group_name] = remaining_url[:index]
            remaining_url = remaining_url[index + len(next_pattern.literal):]
            i += 2
    for ignored_pattern in ignored:
        if ignored_pattern in components:
            del components[ignored_pattern]
    # print(f'Extracted components: {components}')
    return components


def get_structure(item) -> str:
    if isinstance(item, (list, tuple, set)):
        child_structures = [str(get_structure(item)) for item in item]
        if len(set(child_structures)) == 1:
            child_structures = [child_structures[0]]
        if isinstance(item, list):
            return f'list[{", ".join(child_structures)}]'
        if isinstance(item, tuple):
            return f'tuple({", ".join(child_structures)})'
        if isinstance(item, set):
            return f'set{{{", ".join(child_structures)}}}'
    if isinstance(item, Placeholder):
        return str(item)
    if not isinstance(item, dict):
        return type(item).__name__
    return f'dict{{{", ".join([f"{key!r}: {get_structure(value)}" for key, value in item.items()])}}}'


def as_tuple(name, kv: dict):
    if sys.version_info < (3, 7):
        raise RuntimeError('Python 3.7 or higher is required for dictionaries to maintain key insertion order!')
    keys = []
    values = []
    for k, v in kv.items():
        keys.append(k)
        values.append(v)
    namedtuple_type = namedtuple(name, keys)
    return namedtuple_type(*values)


@contextmanager
def local_scope() -> Iterator[None]:
    yield


def hello():
    # extract the caller's stack frame
    frame = inspect.stack()[1]
    print(f"Hello, {os.path.basename(frame.filename)}")


class Unique:
    _seen = set()

    def __new__(cls, value):
        frame = inspect.currentframe().f_back
        key = (frame.f_lineno, value)
        if key in cls._seen:
            return False
        cls._seen.add(key)
        return True


class UnsupportedOperation(AssertionError):
    def __init__(self, *args):
        if not args:
            # Get the calling frame (where the exception was raised)
            frame = inspect.currentframe().f_back
            func_name = frame.f_code.co_name
            file_name = os.path.basename(frame.f_code.co_filename)
            args = (f"Unsupported operation {func_name} invoked in {file_name}!",)
        super().__init__(*args)


def key_to_str(mapping):
    return { str(key): value for key, value in mapping.items() }


if __name__ == '__main__':
    from extract_commit_info import main
    main()
