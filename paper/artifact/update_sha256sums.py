#!/usr/bin/env python3
"""Write SHA256SUMS for all files under paper/artifact except SHA256SUMS itself."""
import hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
lines = []
for p in sorted(HERE.rglob('*')):
    if not p.is_file() or p.name == 'SHA256SUMS':
        continue
    if '__pycache__' in p.parts:
        continue
    rel = p.relative_to(HERE).as_posix()
    lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {rel}")
(HERE / 'SHA256SUMS').write_text('\n'.join(lines) + '\n')
print('wrote SHA256SUMS for', len(lines), 'files')
