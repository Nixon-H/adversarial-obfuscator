#!/bin/bash
# Durable Ghidra measurement harness — decompiles a binary and summarizes
# reconstruction quality metrics. Usage: run_ghidra_measure.sh <binary> <outprefix>
set -e
BIN="$1"; OUT="$2"
GH=/home/nixon/Tools/Ghidra/support/analyzeHeadless
PROJ=$(mktemp -d /tmp/ghidra-proj-XXXX)
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
timeout 600 "$GH" "$PROJ" proj -import "$BIN" -postscript "$SCRIPT_DIR/DecompileExport.java" "${OUT}.decomp.txt" -deleteProject >/dev/null 2>&1 || echo "ghidra rc=$?"
python3 - "${OUT}.decomp.txt" << 'PYEOF'
import re, sys
txt = open(sys.argv[1]).read() if len(sys.argv) > 1 else ''
funcs = re.findall(r'=== FUNCTION (\S+)', txt)
bodies = re.findall(r'=== FUNCTION \S+ @ \S+ ===\n(.*?)(?==== FUNCTION|\Z)', txt, re.DOTALL)
total_lines = sum(b.count('\n') for b in bodies)
print('functions:', len(funcs), 'total decompilation lines:', total_lines)
key = [f for f in funcs if 'feistel' in f.lower() or 'wbc' in f.lower() or 'encrypt' in f.lower()]
print('key functions:', key[:6])
PYEOF
