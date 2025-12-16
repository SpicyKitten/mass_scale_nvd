import os

from pathlib import Path


def get_extension(filepath):
    # return None if not filepath else ''.join(Path(filepath).suffixes[-1:]) or os.path.basename(filepath)
    return None if not filepath else ''.join(Path(filepath).suffixes[-1:]) or None


def main():
    filepaths = {'elf/dl-load.c', 'timezone/australasia', 'posix/Makefile', 'timezone/iso3166.tab', 'manual/search.texi', 'ChangeLog', 'sysdeps/unix/sysv/linux/bits/resource.h', 'timezone/asia', 'timezone/backward', 'timezone/africa', 'timezone/southamerica', 'posix/regex.c', 'timezone/zone.tab', 'sysdeps/unix/getlogin_r.c', 'timezone/checktab.awk', 'timezone/northamerica', 'posix/tst-getlogin.c', 'timezone/europe', 'misc/syslog.c'}
    for filepath in filepaths:
        print(f"filepath: {filepath}")
        print(f'extension: {get_extension(filepath)}')


if __name__ == '__main__':
    main()
