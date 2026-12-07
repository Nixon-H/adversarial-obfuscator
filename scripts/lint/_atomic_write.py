"""Shared atomic source-rewrite primitive for lint repair tools.

LA-671: every rewrite tool wrote transformed source directly with no
atomic replace and no post-transform validation -- an interruption or
bad edit left the tree broken while the tool reported success.  This
helper is the single enforced contract: the rewritten source must
parse, and the write is temp-file + os.replace so a crash can never
leave a truncated file.
"""

import ast
import os


def atomic_write_python(path, new_src):
    """Write *new_src* to *path* atomically after parse validation.

    Returns True when written, False when the rewrite was refused
    because it does not parse.  Raises OSError only for genuine I/O
    failures.
    """
    try:
        ast.parse(new_src)
    except SyntaxError:
        return False
    tmp_path = path + ".atomic-rewrite.tmp"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        fh.write(new_src)
    os.replace(tmp_path, path)
    return True
