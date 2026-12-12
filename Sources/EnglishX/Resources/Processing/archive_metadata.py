"""Allow only files, directories and internal hard links in verified metadata."""
import pathlib
def extract_metadata(tar,destination):
    regular=set();seen=set()
    for member in tar.getmembers():
        path=pathlib.PurePosixPath(member.name)
        if path.is_absolute() or '..' in path.parts or member.name in seen:raise RuntimeError('Unsafe metadata path')
        seen.add(member.name)
        if member.isdir():continue
        if member.islnk():
            target=pathlib.PurePosixPath(member.linkname)
            if target.is_absolute() or '..' in target.parts or member.linkname not in regular:raise RuntimeError('Unsafe metadata hard link')
        elif not member.isfile():raise RuntimeError('Unsupported metadata member')
        regular.add(member.name)
    tar.extractall(destination)
