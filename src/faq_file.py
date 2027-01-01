"""FAQ 파일 읽기와 쓰기.

서버는 여러 프로세스로 돌기 때문에 faq.json이 유일한 기준이다.
고칠 때는 잠근 채로 최신 내용을 읽어 고치고 저장해야 남의 수정이 사라지지 않는다.
"""

import json
import os
import shutil
import tempfile
import threading
from contextlib import contextmanager

try:
    import fcntl
except ImportError:  # Windows는 gunicorn을 쓰지 않아 서버 프로세스가 하나다
    fcntl = None

_thread_lock = threading.Lock()


def read_faq_file(path: str) -> dict:
    """FAQ 파일을 읽는다."""
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    data.setdefault("items", [])
    return data


def faq_file_version(path: str) -> tuple | None:
    """파일이 바뀌었는지 비교할 값. 파일이 없으면 None."""
    try:
        stat = os.stat(path)
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size, stat.st_ino


@contextmanager
def edit_faq_file(path: str):
    """최신 FAQ를 넘겨주고, 오류 없이 끝나면 저장한다. 그동안 다른 쓰기는 기다린다."""
    with _thread_lock, open(f"{path}.lock", "w") as lock_file:
        if fcntl:
            fcntl.flock(lock_file, fcntl.LOCK_EX)  # 파일이 닫히면 풀린다
        data = read_faq_file(path) if os.path.exists(path) else {"items": []}
        yield data
        _write(path, data)


def _write(path: str, data: dict) -> None:
    """읽는 쪽이 쓰다 만 파일을 보지 않도록 임시 파일에 쓴 뒤 바꾼다."""
    fd, tmp_path = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), suffix=".json.tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
        if os.path.exists(path):
            shutil.copymode(path, tmp_path)
        try:
            os.replace(tmp_path, path)
        except PermissionError:
            if os.name != "nt":
                raise
            shutil.copy2(tmp_path, path)  # Windows에서 다른 프로그램이 파일을 열어 둔 경우
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
