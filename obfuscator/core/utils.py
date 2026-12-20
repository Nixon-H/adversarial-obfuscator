import sys, os, zipfile, base64, io, shutil, tempfile, random, hashlib, lzma, struct, time, json, argparse, uuid, re, platform, subprocess, hmac, secrets, ctypes, importlib.util, warnings, string, multiprocessing, socket, threading, concurrent.futures  # noqa: F401 (this line binds a name used by an embedded template)
# Do NOT raise the recursion limit at import.
#
# This line used to be `sys.setrecursionlimit(10000)`, set as a side effect of
# importing a library. On Windows a thread's native stack is 1 MB (Linux and
# macOS give 8 MB), so a limit that the interpreter accepts on those platforms
# overflows the real stack there -- and a native stack overflow is an
# ACCESS_VIOLATION (0xC0000005) that kills the process before Python can raise
# RecursionError or print anything. That is exactly the crash observed on
# windows-latest / CPython 3.14 importing obfuscator.core, at a point where no
# Python-level work was happening.
#
# Code that genuinely needs deeper recursion should raise the limit around the
# operation that needs it, not for every importer of this module.
sys.stderr.flush()
# LA-202: this module used to execute warnings.filterwarnings("ignore") at
# import time, mutating process-global warning state for the host
# application, the tests, and the build runner -- unrelated deprecation,
# resource, and correctness warnings disappeared merely because this
# utility module was imported.  Modules do not own process warning policy;
# applications do.  No replacement: the correct behavior is Python's
# default warning behavior.

#: Recursion depth the transform needs. Kept here, applied only around the work
#: that needs it -- never as an import side effect (see the comment above):
#: on Windows the native stack is 1 MB, so a global high limit turns deep
#: recursion into an ACCESS_VIOLATION that no except clause can catch.
DEEP_RECURSION_LIMIT = 10000


class deep_recursion:
    """Raise the recursion limit for the duration of a deep operation."""

    def __init__(self, limit=DEEP_RECURSION_LIMIT):
        self.limit = limit
        self.previous = None

    def __enter__(self):
        self.previous = sys.getrecursionlimit()
        if self.limit > self.previous:
            sys.setrecursionlimit(self.limit)
        return self

    def __exit__(self, *exc_info):
        try:
            sys.setrecursionlimit(self.previous)
        except Exception:
            pass
        return False


_console = sys.stdout

#: Default file for the build log when logging is redirected.
DEFAULT_LOG_FILE = "build.log"

#: True when the environment asked for the console-to-file redirect.
#: The redirect itself is NOT performed at import time: importing a
#: module must not create or truncate a file in the current working
#: directory.  Entry points call :func:`enable_log_redirect` explicitly.
_LOG_REDIRECT_REQUESTED = os.environ.get('NIXON_LOG_REDIRECT', '1') == '1'

def enable_log_redirect(path=None):
    """Send stdout/stderr to a log file, and return the log path.

    This is the explicit replacement for the import-time side effect
    that used to open ``./build.log`` (mode ``"w"``) as soon as
    ``obfuscator.core.utils`` was imported.  That truncated any
    ``build.log`` in the current working directory — including a file
    that had nothing to do with this project — and it did so merely
    because something imported the module.

    Call it from an entry point that wants a log file.  Returns the log
    path, or ``None`` when the redirect was not requested
    (``NIXON_LOG_REDIRECT=0``) or could not be set up.
    """
    global _console, _log_fd
    if not _LOG_REDIRECT_REQUESTED:
        return None
    target = os.path.abspath(path or DEFAULT_LOG_FILE)
    try:
        _log_fd = open(target, "w", encoding='utf-8')
        try:
            os.chmod(target, 0o600)
        except Exception:
            pass
        _console_fd = os.dup(1)
        os.dup2(_log_fd.fileno(), 1)
        os.dup2(_log_fd.fileno(), 2)
        _console = open(_console_fd, "w", encoding='utf-8')
    except Exception as _e:
        import sys as _sys
        print(f"[utils] Failed to redirect log: {_e}", file=_sys.__stderr__)
        return None
    try:
        _print_banner()
    except Exception:
        pass
    return target
class UI:
    RESET = "\033[0m"; BOLD = "\033[1m"; DIM = "\033[2m"
    BLUE = "\033[34m"; CYAN = "\033[36m"; GREEN = "\033[32m"
    YELLOW = "\033[33m"; RED = "\033[31m"; MAGENTA = "\033[35m"
    current_task = None
    @staticmethod
    def _out(*args, **kwargs):
        try:
            end = kwargs.get("end", "\n")
            msg = " ".join(map(str, args))
            _console.write(msg + end)
            _console.flush()
        except Exception as _e:
            import sys as _sys
            _sys.stderr.write(f"[UI._out] {_e}\n")
    @staticmethod
    def _get_width():
        try: return shutil.get_terminal_size().columns
        except Exception as _e:
            import sys as _sys
            _sys.stderr.write(f"[UI._get_width] {_e}\n")
            return 80
    @staticmethod
    def _fit(msg, max_len):
        if len(msg) <= max_len: return msg
        if max_len < 3: return "..."[:max_len]
        return msg[:max_len-3] + "..."
    @staticmethod
    def update_status(msg):
        width = UI._get_width()
        if msg.strip().startswith("Start:"):
            # Truncate to avoid wrap artifact but maximize space
            clean_msg = msg[:width-1]
        else:
            max_len = max(10, width - 5)
            clean_msg = UI._fit(msg, max_len)
        if UI.current_task:
            UI.current_task.update(value=f"{UI.current_task.original_value} ({clean_msg})")
        else:
            try:
                _console.write(f"\r\033[K {UI.BLUE}│{UI.RESET}   {UI.DIM}↳ {clean_msg}{UI.RESET}")
                _console.flush()
            except Exception: pass
    @staticmethod
    def prompt(msg, secret=False):
        try:
            if secret:
                # Secrets must never traverse echoing readline input.  getpass
                # writes its own prompt to the terminal and disables echo where
                # the platform supports it.
                import getpass
                return getpass.getpass(
                    f"\n {UI.YELLOW} [?] {msg}{UI.RESET}").strip()
            _console.write(f"\n {UI.YELLOW} [?] {msg}{UI.RESET}")
            _console.flush()
            val = sys.stdin.readline()
            return val.strip() if val else ""
        except Exception: return ""
    @staticmethod
    def banner():
        logo = [
            r"┌──────────────────────────────────────────────────────────────┐",
            r"│  ███╗   ██╗██╗██╗  ██╗ ██████╗ ███╗   ██╗   ██████╗██████╗   │",
            r"│  ████╗  ██║██║╚██╗██╔╝██╔═══██╗████╗  ██║  ██╔════╝██╔══██╗  │",
            r"│  ██╔██╗ ██║██║ ╚███╔╝ ██║   ██║██╔██╗ ██║  ██║     ██████╔╝  │",
            r"│  ██║╚██╗██║██║ ██╔██╗ ██║   ██║██║╚██╗██║  ██║     ██╔══██╗  │",
            r"│  ██║ ╚████║██║██╔╝ ██╗╚██████╔╝██║ ╚████║  ╚██████╗██║  ██║  │",
            r"│  ╚═╝  ╚═══╝╚═╝╚═╝  ╚═╝ ╚═════╝ ╚═╝  ╚═══╝   ╚═════╝╚═╝  ╚═╝  │",
            r"│                                                              │",
            r"│  [ v2.0 ]  >> ADVANCED PYTHON OBFUSCATION SYSTEM <<          │",
            r"│  ──────────────────────────────────────────────────────────  │",
            r"│  Target  : Universal Multi-Arch (Win/Lin/Mac/Android)        │",
            r"│  Profile : Maximum Protection (Phased VM + Cloud Auth)       │",
            r"└──────────────────────────────────────────────────────────────┘"
        ]
        print(f"{UI.CYAN}{UI.BOLD}")
        for line in logo:
            print(line)
        print(f"{UI.RESET}")
    @staticmethod
    def section(title):
        UI._out(f"\n {UI.BLUE}╭── [ {UI.BOLD}{title}{UI.RESET}{UI.BLUE} ]{UI.RESET}")
        UI._out(f" {UI.BLUE}│{UI.RESET}")
    @staticmethod
    def item(key, value, status=None):
        status_str = ""
        if status == "OK" or status == "ACTIVE" or status == "PASS": status_str = f"[{UI.GREEN}✓{UI.RESET}]"
        elif status == "FAIL": status_str = f"[{UI.RED}✗{UI.RESET}]"
        elif status: status_str = f"[{UI.CYAN}{status}{UI.RESET}]"
        key_padded = f"{key:<18}"
        UI._out(f" {UI.BLUE}├──{UI.RESET} {key_padded}: {UI.BOLD}{value}{UI.RESET} {status_str}")
    @staticmethod
    def check_tools(tools_dict):
        UI._out(f" {UI.BLUE}└──{UI.RESET} Dependencies      : ", end="")
        for tool, available in tools_dict.items():
            mark = f"{UI.GREEN}[✓]{UI.RESET}" if available else f"{UI.RED}[✗]{UI.RESET}"
            try: _console.write(f"{tool.upper()} {mark}  "); _console.flush()
            except Exception: pass
        UI._out("")
    @staticmethod
    def dot_item(key, value, status="OK"):
        status_str = ""
        if status in ["OK", "SUCCESS", "PASS", "SCORCHED"]: status_str = f"[{UI.GREEN}✓{UI.RESET}]"
        elif status in ["FAIL", "ERROR"]: status_str = f"[{UI.RED}✗{UI.RESET}]"
        else: status_str = f"[{UI.CYAN}{status}{UI.RESET}]"
        term_width = UI._get_width()
        overhead = 9 
        status_clean = re.sub(r'\033\[[0-9;]*m', '', status_str)
        key_width = 18
        available_for_content = max(10, term_width - len(status_clean) - overhead - 2)
        val_width = available_for_content - key_width
        key_str = UI._fit(str(key), key_width)
        val_str = UI._fit(str(value), val_width)
        val_clean = re.sub(r'\033\[[0-9;]*m', '', val_str)
        overhead_real = 9
        used_width = overhead_real + key_width + len(val_clean) + len(status_clean)
        dots_needed = max(2, term_width - used_width)
        dots = " " * dots_needed
        key_padded = f"{key_str:<{key_width}}"
        UI._out(f" {UI.BLUE}├──{UI.RESET} {key_padded}: {UI.BOLD}{val_str}{UI.RESET} {UI.DIM}{dots}{UI.RESET} {status_str}")
    @staticmethod
    def print_table(headers, rows):
        col_widths = [len(h) + 2 for h in headers]
        for row in rows:
            for i, cell in enumerate(row):
                if i < len(col_widths): col_widths[i] = max(col_widths[i], len(str(cell)) + 2)
        UI._out(f" {UI.BLUE}┌" + "┬".join(["─" * w for w in col_widths]) + f"┐{UI.RESET}")
        header_str = "│".join([f" {h.ljust(w-1)}" for h, w in zip(headers, col_widths)])
        UI._out(f" {UI.BLUE}│{UI.RESET}" + header_str + f"{UI.BLUE}│{UI.RESET}")
        UI._out(f" {UI.BLUE}├" + "┼".join(["─" * w for w in col_widths]) + f"┤{UI.RESET}")
        for row in rows:
            row_str = ""
            for i, cell in enumerate(row):
                if i >= len(col_widths): continue
                color = UI.RESET
                if "PASS" in str(cell) or "Match" in str(cell): color = UI.GREEN
                elif "FAIL" in str(cell) or "Mismatch" in str(cell): color = UI.RED
                content = str(cell).ljust(col_widths[i]-1)
                row_str += f" {color}{content}{UI.RESET}{UI.BLUE}│{UI.RESET}"
            UI._out(f" {UI.BLUE}│{UI.RESET}" + row_str)
        UI._out(f" {UI.BLUE}└" + "┴".join(["─" * w for w in col_widths]) + f"┘{UI.RESET}")
    @staticmethod
    def fail(msg):
        UI._out(f" {UI.BLUE}│{UI.RESET}   {UI.RED}↳ [ERROR] {msg}{UI.RESET}")
    @staticmethod
    def warn(msg):
        UI._out(f" {UI.BLUE}│{UI.RESET}   {UI.YELLOW}↳ [WARN] {msg}{UI.RESET}")
    class Task:
        def __init__(self, key, value, init_status="PENDING", prefix="├──"):
            self.key = key
            self.value = value
            self.original_value = value
            self.status = init_status
            self.prefix = prefix
            self.start_time = time.time()
            self._stop_event = threading.Event()
            self._thread = threading.Thread(target=self._tick)
            self._thread.daemon = True
            self._thread.start()
            self._print()
        def _print(self, end=""):
            clear_line = "\033[K"
            connector_color = UI.BLUE
            status_str = ""
            if self.status == "PENDING":
                connector_color = UI.YELLOW
                status_str = f"[{UI.YELLOW}⚡{UI.RESET}]"
            elif self.status in ["OK", "ACTIVE", "PASS", "SUCCESS"]: 
                connector_color = UI.GREEN
                status_str = f"[{UI.GREEN}✓{UI.RESET}]"
            elif self.status in ["FAIL", "ERROR", "FAILED"]: 
                connector_color = UI.RED
                status_str = f"[{UI.RED}✗{UI.RESET}]"
            elif self.status: 
                status_str = f"[{UI.CYAN}{self.status}{UI.RESET}]"
            else:
                status_str = f"[{UI.YELLOW}..{UI.RESET}]"
            term_width = UI._get_width()
            status_clean = re.sub(r'\033\[[0-9;]*m', '', status_str)
            overhead = 10 
            available_for_content = max(10, term_width - len(status_clean) - overhead - 2)
            key_width = 18 
            val_width = available_for_content - key_width
            key_str = UI._fit(self.key, key_width)
            current_duration = time.time() - self.start_time
            if self.status == "PENDING" and not self._stop_event.is_set():
                 val_str = f"{UI._fit(str(self.value), val_width)} ({current_duration:.1f}s)"
            else:
                 val_str = UI._fit(str(self.value), val_width)
            val_clean = re.sub(r'\033\[[0-9;]*m', '', val_str)
            status_clean = re.sub(r'\033\[[0-9;]*m', '', status_str)
            
            prefix_clean = re.sub(r'\033\[[0-9;]*m', '', self.prefix)
            overhead = 6 + len(prefix_clean)
            
            used_width = overhead + key_width + len(val_clean) + len(status_clean)
            dots_needed = max(2, term_width - used_width)
            dots = " " * dots_needed
            key_padded = f"{key_str:<{key_width}}"
            msg = f"\r{clear_line} {connector_color}{self.prefix}{UI.RESET} {key_padded}: {UI.BOLD}{val_str}{UI.RESET} {UI.DIM}{dots}{UI.RESET} {status_str}"
            UI._out(msg, end=end)
        def _tick(self):
            while self._stop_event and not self._stop_event.is_set():
                self._print()
                time.sleep(0.1)
        def update(self, value=None, status=None):
            if value: self.value = value
            if status: self.status = status
        def success(self, value=None):
            self._stop()
            duration = time.time() - self.start_time
            if value: self.value = f"{value} ({duration:.2f}s)"
            elif self.original_value: self.value = f"{self.original_value} ({duration:.2f}s)"
            else: self.value = f"{self.value} ({duration:.2f}s)"
            self.status = "SUCCESS"
            self._print(end="\n")
        def fail(self, msg=None):
            self._stop()
            duration = time.time() - self.start_time
            if msg: self.value = f"{self.value} ({msg}) ({duration:.2f}s)"
            else: self.value = f"{self.value} ({duration:.2f}s)"
            self.status = "FAIL"
            self._print(end="\n")
        def _stop(self):
            if self._stop_event: self._stop_event.set()
            if self._thread: self._thread.join(timeout=2.0)
            self._stop_event = None
            self._thread = None
        def __enter__(self): 
            UI.current_task = self
            return self
        def __exit__(self, exc_type, exc_val, exc_tb):
            self._stop()
            UI.current_task = None
            if exc_type: self.fail(str(exc_val))
            elif self.status == "PENDING": self.success()
    @staticmethod
    def fatal(msg):
        UI._out(f"\n {UI.RED}[FATAL ERROR] {msg}{UI.RESET}")
        sys.exit(1)
def check_dependencies():
    import shutil
    UI.banner()
    UI.section("SYSTEM CHECK")
    results = {"python_ok": False, "tools": {}}
    py_ver = sys.version_info
    ver_str = f"{py_ver.major}.{py_ver.minor}.{py_ver.micro} ({sys.platform})"
    if py_ver.major >= 3 and py_ver.minor >= 8:
        results["python_ok"] = True
        UI.item("Python Version", ver_str, "OK")
    else:
        UI.item("Python Version", ver_str, "FAIL")
        UI.fail("Python 3.8+ recommended")
    # Nuitka dropped 2026-12-03: probing for a compiler the architecture
    # no longer uses printed "NUITKA [x]" in every SYSTEM CHECK, reading as a
    # failure to operators when nothing was wrong.
    tools_to_check = ["strip", "llvm-strip", "upx", "docker"]
    for tool in tools_to_check:
        results["tools"][tool] = shutil.which(tool) is not None
    UI.check_tools(results["tools"])
    if not results["tools"]["llvm-strip"] and not results["tools"]["strip"]:
        UI.fail("No strip tool found. Binary size will be larger.")
    if not results["tools"]["upx"]:
        UI.fail("UPX not found. Compression disabled.")
    return results

def fast_xor_bytes(data, key):
    key = bytes(key)
    k_len = len(key)
    return bytes([b ^ key[i % k_len] for i, b in enumerate(data)])


STREAM_XOR_MAGIC = b"NXS1"
STREAM_XOR_NONCE_BYTES = 16
STREAM_XOR_KEY_BYTES = 32


def _validate_nxs1_key(key):
    key = bytes(key)
    if len(key) != STREAM_XOR_KEY_BYTES:
        raise ValueError("NXS1 key must be exactly 32 bytes")
    return key


def stream_xor_bytes(data, key, nonce):
    """XOR ``data`` with a SHA-256 counter-mode keystream.

    This is a stdlib-only stream construction for artifact packing. Unlike a
    repeating-key XOR, a known plaintext prefix reveals only the keystream for
    this nonce and does not expose a reusable key. The nonce is not secret.
    It is unauthenticated: no tag/MAC is produced or checked.
    """
    key = _validate_nxs1_key(key)
    nonce = bytes(nonce)
    if len(nonce) != STREAM_XOR_NONCE_BYTES:
        raise ValueError("NXS1 nonce must be exactly 16 bytes")
    out = bytearray()
    counter = 0
    while len(out) < len(data):
        block = hashlib.sha256(
            key + nonce + counter.to_bytes(8, "big")).digest()
        out.extend(block)
        counter += 1
    return bytes(c ^ k for c, k in zip(data, out[:len(data)]))


def stream_xor_envelope(data, key, *, context=b""):
    """Seal bytes as magic||nonce||stream ciphertext, deterministically.

    The nonce is derived from the key, plaintext digest, and caller-supplied
    context. This keeps fixed-build-id output deterministic while ensuring
    different plaintexts or roles do not share a keystream. The construction
    is packing protection, not a replacement for authenticated encryption.
    """
    data = bytes(data)
    key = _validate_nxs1_key(key)
    context = bytes(context)
    digest = hashlib.sha256(data).digest()
    nonce = hashlib.sha256(
        b"nx-stream-nonce:" + key + context + digest).digest()[:STREAM_XOR_NONCE_BYTES]
    return STREAM_XOR_MAGIC + nonce + stream_xor_bytes(data, key, nonce)


def stream_xor_open(data, key):
    """Open a stream envelope; raise ValueError for malformed input.

    NXS1 is an unauthenticated packing transform: this function checks only
    the magic and minimum length, reconstructs the keystream, and XORs. It
    makes no ciphertext-integrity or authenticity claim; modified ciphertext
    yields correspondingly modified plaintext.
    """
    data = bytes(data)
    key = _validate_nxs1_key(key)
    if not data.startswith(STREAM_XOR_MAGIC):
        raise ValueError("not an NXS1 stream envelope")
    nonce_start = len(STREAM_XOR_MAGIC)
    nonce_end = nonce_start + STREAM_XOR_NONCE_BYTES
    if len(data) < nonce_end:
        raise ValueError("truncated NXS1 stream envelope")
    nonce = data[nonce_start:nonce_end]
    return stream_xor_bytes(data[nonce_end:], key, nonce)

# MEASURED C-LEGAL UNICODE POOL (2026-11-20). These identifiers are
# compiled into generated C (the Cython blob), and C99/C11 restrict which
# non-ASCII characters may appear in identifiers regardless of what
# Python's isidentifier() accepts. Measured with clang -std=c99
# -ferror-limit=0, one identifier per line, over every candidate in the
# old draw (910 candidates, 139 illegal): the first measurement attempt
# bundled 40 identifiers per line and clang's default error limit
# truncated the report, which hid most of the illegal characters and made
# the "fix" itself still flaky. An illegal draw fails the ENTIRE blob
# build, so native builds were FLAKY (some draws compiled, some did not).
# This is effectively the C99 Annex D.1 table: Latin Ext-A/B and IPA
# sub-ranges, Greek, Cyrillic, Hiragana; whole blocks like Cherokee,
# Runic, Devanagari, Hebrew, Arabic, Thai, Georgian are absent from it.
# Combining marks (U+0483-0487, U+3099-309A) are excluded even where
# legal: they cannot start an identifier. CJK is capped at U+9FA5 (the
# C99 table; beyond it is unmeasured).
C_LEGAL_BABEL_RANGES = [
    (0x0100, 0x01C2),
    (0x01C4, 0x01F5),
    (0x01FA, 0x0217),
    (0x0250, 0x02A8),
    (0x0386, 0x0386),
    (0x0388, 0x038A),
    (0x038C, 0x038C),
    (0x038E, 0x03A1),
    (0x03A3, 0x03CE),
    (0x03D0, 0x03D6),
    (0x03DA, 0x03DA),
    (0x03DC, 0x03DC),
    (0x03DE, 0x03DE),
    (0x03E0, 0x03E0),
    (0x03E2, 0x03F3),
    (0x0401, 0x040C),
    (0x040E, 0x044F),
    (0x0451, 0x045C),
    (0x045E, 0x0481),
    (0x0490, 0x04C4),
    (0x04C7, 0x04C8),
    (0x04CB, 0x04CC),
    (0x04D0, 0x04EB),
    (0x04EE, 0x04F5),
    (0x04F8, 0x04F9),
    (0x3041, 0x3093),
    (0x4E00, 0x9FA5),
]


def get_random_var_name(prefix="NX", ascii_only=False):
    """A random identifier.

    ``ascii_only=True`` restricts the suffix to [A-Za-z], which is what a
    NATIVE build needs (measured 2026-11-20). Non-ASCII identifiers reach
    Cython, and on the farm runner images (Python 3.11 + Cython 3.0.12) Cython
    raises
        UnicodeEncodeError: 'latin-1' codec can't encode characters in
        position 115899-115905: ordinal not in range(256)
    while the same source compiles locally on 3.13/Cython 3.2. The identifier
    also has close to zero protection value in the blob, because Cython
    transliterates it into ASCII C symbols anyway (measured: 0 non-ASCII bytes
    in the generated C). ASCII is therefore not a weakening here -- it is the
    same shipped artifact, minus a build that fails on two of three runners.

    The babel pool is kept for the pure-Python path, where the unicode form
    really does reach the shipped source.
    """
    # SCOPED, NOT VIA os.environ (measured 2026-11-20). An earlier attempt
    # read NIXON_ASCII_IDS from the environment, which is process-global: it
    # leaked into later calls and broke the renamer tests, which legitimately
    # expect a babel name. Callers pass ascii_only explicitly instead.
    if ascii_only:
        # SAME SHAPE AS THE BABEL POOL: `_nixon_<suffix>`, with the caller's
        # prefix ignored. The first ASCII variant embedded the original name
        # (`mix_aBcDeFgH`), which is a protection regression, not a readability
        # feature: the stem survives into the Cython-generated C as a readable
        # hint about the source name, while the babel pool gave the analyst
        # nothing. Measured on the renamer tests, which assert the original
        # name no longer appears in the output at all.
        return "_nixon_%s" % ("".join(
            random.choice("abcdefghijklmnopqrstuvwxyz"
                          "ABCDEFGHIJKLMNOPQRSTUVWXYZ")
            for _ in range(random.randint(8, 14))))
    babel_ranges = C_LEGAL_BABEL_RANGES
    suffix = ""
    for _ in range(random.randint(5, 10)):
        found = False
        for _ in range(20):
            r_start, r_end = random.choice(babel_ranges)
            char_code = random.randint(r_start, r_end)
            char = chr(char_code)
            if ("_" + char).isidentifier() and char.isprintable():
                suffix += char
                found = True
                break
        if not found:
            suffix += random.choice(['A', 'B', 'C', 'X', 'Y', 'Z'])
    name = f"_nixon_{suffix}"
    # NFKC invariance is not cosmetic: Python normalises identifiers at
    # compile time, so `def <name>` binds the NFKC-normalised key while a
    # runtime `globals().get("<raw name>")` looks up the raw string.  A
    # non-invariant name (17% of the old draw: combining sequences such as
    # Bengali ঁ or Devanagari ़) made the kill ladder's server alert look
    # up a key that does not exist -- the webhook silently missed every
    # strict-kill in those builds, and the snippet test flaked the same
    # way.  Redraw until raw == normalised.
    import unicodedata as _unicodedata
    for _ in range(50):
        if _unicodedata.normalize("NFKC", name) == name:
            return name
        suffix = ""
        for _ in range(random.randint(5, 10)):
            found = False
            for _ in range(20):
                r_start, r_end = random.choice(babel_ranges)
                char = chr(random.randint(r_start, r_end))
                if ("_" + char).isidentifier() and char.isprintable():
                    suffix += char
                    found = True
                    break
            if not found:
                suffix += random.choice(['A', 'B', 'C', 'X', 'Y', 'Z'])
        name = f"_nixon_{suffix}"
    # The ASCII fallback is always invariant.
    return "_nixon_" + "".join(random.choices('ABCDEFGHJKMNPQRSTUVWXYZ', k=8))
FUNC_NEXT_H = get_random_var_name("NEXT_H")
FUNC_REM_ENT = get_random_var_name("REM_ENT")
FUNC_SEC_WIPE = get_random_var_name("SEC_WIPE")
FUNC_PROT_EXEC = get_random_var_name("PROT_EXEC")
FUNC_GC_SHIELD = get_random_var_name("GC_SHIELD")
FUNC_GC_RESTORE = get_random_var_name("GC_RESTOR")
FUNC_HIDE_OBJ = get_random_var_name("HIDE_OBJ")
FUNC_FAKE_ENC = get_random_var_name("FAKE_ENC")
FUNC_FAKE_DEC = get_random_var_name("FAKE_DEC")
FUNC_DECOY_XFORM = get_random_var_name("DECOY_T")
FUNC_PIPE_WRAP = get_random_var_name("PIPE_WRAP")
FUNC_STACK_XOR = get_random_var_name("STACK_XOR")
FUNC_STATE_INIT = get_random_var_name("ST_INIT")
FUNC_STATE_STG0 = get_random_var_name("ST_STG0")
FUNC_STATE_REC = get_random_var_name("ST_REC")
FUNC_STATE_ON1 = get_random_var_name("ST_ON1")
FUNC_STATE_ZIP1 = get_random_var_name("ST_ZIP1")
FUNC_STATE_ON2 = get_random_var_name("ST_ON2")
FUNC_STATE_DEC1 = get_random_var_name("ST_DEC1")
FUNC_STATE_VM = get_random_var_name("ST_VM")
FUNC_STATE_PAD = get_random_var_name("ST_PAD")
FUNC_STATE_LOAD = get_random_var_name("ST_LOAD")
FUNC_STATE_EXEC = get_random_var_name("ST_EXEC")
def _print_banner():
    try:
        cols = shutil.get_terminal_size().columns
    except Exception:
        cols = 80
    if cols >= 82:
        banner = """
╔══════════════════════════════════════════════════════════════════════════════╗
║                                                                              ║
║    ███╗   ██╗██╗██╗  ██╗ ██████╗ ███╗   ██╗     ██████╗██████╗ ██╗   ██╗     ║
║    ████╗  ██║██║╚██╗██╔╝██╔═══██╗████╗  ██║    ██╔════╝██╔══██╗╚██╗ ██╔╝     ║
║    ██╔██╗ ██║██║ ╚███╔╝ ██║   ██║██╔██╗ ██║    ██║     ██████╔╝ ╚████╔╝      ║
║    ██║╚██╗██║██║ ██╔██╗ ██║   ██║██║╚██╗██║    ██║     ██╔══██╗  ╚██╔╝       ║
║    ██║ ╚████║██║██╔╝ ██╗╚██████╔╝██║ ╚████║    ╚██████╗██║  ██║   ██║        ║
║    ╚═╝  ╚═══╝╚═╝╚═╝  ╚═╝ ╚═════╝ ╚═╝  ╚═══╝     ╚═════╝╚═╝  ╚═╝   ╚═╝        ║
║                                                                              ║
║                 ░▒▓█  ADVANCED PYTHON OBFUSCATOR  █▓▒░                       ║
║                 ════════════════════════════════════════                     ║
║             >> LAYER ENCRYPTION  >> VM PROTECTION  >> ANTI-DEBUG             ║
║             >> CODE MUTATION     >> AST TRANSFORM  >> SECURE PACK            ║
║                                                                              ║
║           [====================================================]             ║
║                        PROTECTION LEVEL: MAXIMUM                             ║
║           [====================================================]             ║
║                                                                              ║
╚══════════════════════════════════════════════════════════════════════════════╝
"""
    else:
        banner = """
┌───────────────────────────────────┐
│ ░█▄░█ █ ▀▄▀ █▀█ █▄░█  █▀▀ █▀█ █▄█ │
│ ░█░▀█ █ █░█ █▄█ █░▀█  █▄▄ █▀▄ ░█░ │
├───────────────────────────────────┤
│    ADVANCED PYTHON OBFUSCATOR     │
├───────────────────────────────────┤
│  ▸ LAYER ENCRYPTION               │
│  ▸ VM PROTECTION                  │
│  ▸ ANTI-DEBUG                     │
│  ▸ CODE MUTATION                  │
│  ▸ AST TRANSFORM                  │
│  ▸ SECURE PACK                    │
├───────────────────────────────────┤
│     PROTECTION: ████████ MAX      │
└───────────────────────────────────┘
"""
    print(banner)
def _numpy_available():
    """In-process numpy capability answer via np_safe — never a subprocess."""
    try:
        from obfuscator.core.np_safe import np as _np, _Unavailable as _U
        return not isinstance(_np, _U)
    except Exception:
        return False


def _probe_numpy():
    """Is numpy importable *and* working?

    Historical note: this probe once spawned a subprocess because on Windows
    with CPython 3.14 numpy crashes the interpreter natively while importing
    and no except clause can catch that. The subprocess protection now lives
    in the platform check inside ``np_safe`` — on the crashing pairing numpy
    is never imported at all — so the probe is a plain in-process capability
    question and costs nothing when numpy is absent.
    """
    return _numpy_available()


#: Line audit LA-203: this used to be ``HAS_NUMPY = _probe_numpy()`` at module
#: scope — a *subprocess* spawned on every import of this module, with a 60s
#: timeout, in a file whose own docstring claimed the probe was lazy. On
#: constrained or offline hosts merely importing obfuscator.core stalled.
#: The probe is now genuinely lazy AND a plain static attribute: a flag object
#: that resolves the capability through np_safe's in-process platform-guarded
#: import (no subprocess — the native-crash concern that motivated the
#: subprocess is already handled there by the Windows/3.14 platform check)
#: the first time its truthiness is evaluated, and caches the answer.
class _LazyNumpyFlag:
    """Numpy capability flag that probes on first evaluation, never at import."""

    def __init__(self):
        self._resolved = None

    def _probe(self):
        if self._resolved is None:
            self._resolved = _numpy_available()
        return self._resolved

    def __bool__(self):
        return self._probe()

    def __eq__(self, other):
        if isinstance(other, bool):
            return self._probe() == other
        return NotImplemented

    def __ne__(self, other):
        eq = self.__eq__(other)
        if eq is NotImplemented:
            return eq
        return not eq

    def __repr__(self):
        return "HAS_NUMPY(%r)" % (self._resolved,)


HAS_NUMPY = _LazyNumpyFlag()
STRING_SESSION_KEY = secrets.token_bytes(32)
def _next_h_impl(current, step):
    return int.from_bytes(hashlib.sha256(str(current).encode() + str(step).encode()).digest()[:8], 'little')
globals()[FUNC_NEXT_H] = _next_h_impl
next_h = _next_h_impl
# Loader-embedded definition of the FUNC_NEXT_H chaining hash. The
# loader template calls {FUNC_NEXT_H}(h, step) ~15 times but never
# defined it (this slot was None, emitting a literal "None" line).
# Brace-free so apply_vars/.format pass it through untouched.
NEXT_H_SOURCE = (
    "def " + FUNC_NEXT_H + "(current, step):\n"
    "    import hashlib as _nx_hh\n"
    "    return int.from_bytes(_nx_hh.sha256(str(current).encode() + str(step).encode()).digest()[:8], 'little')\n"
)
class ConfigManager:
    CONFIG_FILE=os.path.join(os.path.expanduser("~"),".nixon_builder_config.json")
    def __init__(self):self.config=self._load()
    def _load(self):
        if not os.path.exists(self.CONFIG_FILE):return {}
        # Never swallow a read/parse failure: the next save() would write {}
        # over the file and silently destroy the user's stored tokens.
        try:
            with open(self.CONFIG_FILE,"r", encoding='utf-8')as f:return json.load(f)
        except (OSError, ValueError) as exc:
            raise SystemExit(
                f"cannot read config {self.CONFIG_FILE}: {exc}; refusing to "
                "start with an empty config (a later save would overwrite it)"
            ) from exc
    def save(self):
        # Owner-only from creation, atomically replaced only after a complete
        # fsync. os.replace replaces a symlink itself rather than following it,
        # so a hostile CONFIG_FILE path cannot redirect secret writes elsewhere.
        directory = os.path.dirname(os.path.abspath(self.CONFIG_FILE))
        os.makedirs(directory, exist_ok=True)
        fd, temp_path = tempfile.mkstemp(
            prefix=".nixon-config-", suffix=".tmp", dir=directory)
        try:
            try:
                os.fchmod(fd, 0o600)
            except AttributeError:
                # Windows has no fchmod(2); the path-based form is the
                # documented portable fallback used across the codebase.
                # Genuine posix fchmod failures propagate: the atomic-save
                # contract is fail-closed (test_fchmod_failure_preserves_original).
                os.chmod(temp_path, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.config, f, indent=4)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp_path, self.CONFIG_FILE)
        finally:
            try:
                os.unlink(temp_path)
            except FileNotFoundError:
                pass
        print(f" [+] Configuration saved to {self.CONFIG_FILE}")
    def get(self,key,default=None):return self.config.get(key,default)
    def set(self,key,value):self.config[key]=value
    def run_wizard(self):
        """Retired first-run prompt path.

        The old implementation prompted for bearer tokens through echoing
        readline input and wrote only the legacy flat store.  Credential setup
        now lives in the unified ``obfuscator init`` wizard (hidden entry,
        validation, and the store split-brain fixed).  This method deliberately
        does not prompt or mutate config; zero-argument invocation can still
        call it for backwards-compatible direction.
        """
        print("\n[*] Interactive setup moved to `obfuscator init`")
        print("    Run `obfuscator init` for the unified credential/configuration wizard.")
        print("    No legacy token prompts remain; secrets are never echoed to the terminal.")
#: Default Tor SOCKS proxy (``host:port``).  Overridable per-process via
#: the ``NIXON_TOR_PROXY`` env var (e.g. ``"127.0.0.1:9150"`` for Tor
#: Browser's default port).  Read at farm ``__init__`` time so tests can
#: monkeypatch ``os.environ`` without a reload.
DEFAULT_TOR_PROXY = "127.0.0.1:9050"


def resolve_tor_proxy(explicit=None):
    # type: (object) -> str
    """Return the Tor proxy endpoint as ``"host:port"``.

    Precedence: explicit ``tor_proxy`` argument > ``NIXON_TOR_PROXY``
    env var > :data:`DEFAULT_TOR_PROXY`.  Malformed values fall back to
    the default (never raise — proxy misconfig must not fail a build;
    ``requests`` will surface connectivity errors instead).
    """
    raw = explicit or os.environ.get("NIXON_TOR_PROXY") or DEFAULT_TOR_PROXY
    try:
        host, _, port = str(raw).strip().partition(":")
        port_i = int(port)
        if not host or not (1 <= port_i <= 65535):
            raise ValueError("bad tor proxy %r" % (raw,))
        return "%s:%d" % (host, port_i)
    except Exception:
        return DEFAULT_TOR_PROXY


def tor_proxies(explicit=None):
    # type: (object) -> dict
    """``requests``-style proxies dict for the resolved Tor endpoint."""
    ep = resolve_tor_proxy(explicit)
    url = "socks5h://%s" % (ep,)
    return {"http": url, "https": url}


def _github_retry_after(response, default=2.0):
    """Seconds to wait before retrying, honouring the rate-limit headers.

    GitHub signals a rate limit with ``Retry-After`` (seconds, or an
    HTTP-date) and/or ``X-RateLimit-Reset`` (a unix timestamp).  The old
    code ignored both and used a fixed sleep, so a 429 was retried far
    too early and the request was rate-limited again.

    Never raises: a missing or malformed header falls back to *default*.
    """
    if response is None:
        return default
    headers = getattr(response, "headers", None) or {}
    try:
        raw = headers.get("Retry-After") or headers.get("retry-after")
        if raw is not None:
            raw_s = str(raw).strip()
            try:
                value = float(raw_s)
            except (TypeError, ValueError):
                value = None
            if value is None:
                # RFC 9110 permits an HTTP-date as well as delta-seconds.
                try:
                    from email.utils import parsedate_to_datetime
                    import time as _time
                    when = parsedate_to_datetime(raw_s).timestamp()
                    value = max(0.0, when - _time.time())
                except (TypeError, ValueError, OverflowError):
                    value = None
            if value is not None and value >= 0:
                return min(value, _GITHUB_MAX_BACKOFF)
    except (TypeError, ValueError):
        pass
    try:
        reset = headers.get("X-RateLimit-Reset") or headers.get("x-ratelimit-reset")
        if reset is not None:
            import time as _time
            when = float(str(reset).strip())
            delta = when - _time.time()
            if delta > 0:
                return min(delta, _GITHUB_MAX_BACKOFF)
    except (TypeError, ValueError, OverflowError, OSError):
        pass
    return default


#: Per-request timeout for GitHub API calls that had none.
_GITHUB_REQUEST_TIMEOUT = 30

#: Upper bound on any single backoff wait.
_GITHUB_MAX_BACKOFF = 60.0

#: Overall deadline for waiting on a cloud build to finish.  Without it
#: a run that never completes left the CLI polling forever.  GitHub-hosted
#: runner allocation latency on this account is empirically 20-45+ minutes
#: (measured 2026-11-29: trivial echo workflow queued 20 minutes, matrix
#: jobs longer), so the historical 1800s was shorter than the queue alone.
#: Default raised to 90 minutes; NIXON_FARM_WAIT_DEADLINE overrides.
try:
    _GITHUB_WAIT_DEADLINE = int(os.environ.get("NIXON_FARM_WAIT_DEADLINE", "5400"))
except (TypeError, ValueError):
    _GITHUB_WAIT_DEADLINE = 5400


def _github_backoff(attempt, response=None, base=2.0):
    """Sleep for the right amount before a retry.

    Honours ``Retry-After`` when the server sent one, otherwise uses
    capped exponential backoff.
    """
    import time as _time
    delay = _github_retry_after(response, default=base * (2 ** attempt))
    delay = min(max(delay, 0.0), _GITHUB_MAX_BACKOFF)
    if delay > 0:
        _time.sleep(delay)
    return delay


def _confined_member_path(base_dir, member_name):
    """The resolved destination of an archive member, or raise.

    A member named ``../x`` (or one behind a symlink) would otherwise
    write outside the extraction directory (ZipSlip / tar traversal).
    The check is on the RESOLVED destination, so neither a ``..``
    component nor a symlinked member can escape.

    Every archive this project extracts goes through here, so the
    build-farm paths and the tool-download path share one check rather
    than each growing its own.  The implementation lives in
    ``obfuscator/core/archive_safety.py`` so that the build scripts
    can use it without importing this module (which has import-time
    side effects).
    """
    from obfuscator.core.archive_safety import confined_member_path
    return confined_member_path(base_dir, member_name)


def _extract_zip_confined(zip_path, output_dir):
    """Extract *zip_path* into *output_dir*, refusing to escape it."""
    from obfuscator.core.archive_safety import extract_zip_confined
    return extract_zip_confined(zip_path, output_dir)


def _extract_tar_confined(tar_path, output_dir, mode="r:*"):
    """Extract *tar_path* into *output_dir*, refusing to escape it."""
    from obfuscator.core.archive_safety import extract_tar_confined
    return extract_tar_confined(tar_path, output_dir, mode)


def _artifact_sign_key(explicit_hex=None):
    """Resolve the farm artifact HMAC key (bytes) or ``None``.

    Precedence: explicit hex string > ``NIXON_ARTIFACT_KEY_HEX`` >
    ``NIXON_SIGN_KEY`` (see ``scripts/artifact_sign.resolve_key``,
    ADR-0005). Never raises: unconfigured/malformed means
    opportunistic-unsigned operation with an auditable log line.
    """
    try:
        if explicit_hex:
            _k = bytes.fromhex(str(explicit_hex).strip())
            if _k:
                return _k
    except (ValueError, TypeError, AttributeError):
        pass
    try:
        from scripts.artifact_sign import resolve_key as _resolve_artifact_key
        return _resolve_artifact_key()
    except Exception:
        return None


def _verify_download_zip(zip_path, artifact_name, sign_key):
    """Verify-before-extract gate for one downloaded farm zip.

    Returns True when extraction is allowed.  Raises ``ValueError`` when
    it is not: a signature mismatch, unreadable sidecars, signature
    sidecars present with no key configured, or -- since LA-1260 -- any
    unsigned artifact.  The earlier "auditable downgrade" for missing
    sidecars was the bypass itself: a farm could simply omit signatures
    and extract unverified executables.

    The farm identity is pinned when one is configured: a sidecar
    minted by a *different* farm is a mismatch, not a pass.  That closes
    the "no per-farm identity" limit ADR-0005 recorded.

    An Ed25519 public key is enough to enforce the gate: the verifier
    holds no secret, so it cannot mint a sidecar it would later accept.
    """
    import logging as _logging
    _log = _logging.getLogger("scripts.artifact_sign")
    try:
        from scripts import artifact_sign as _as
        _names = _as.zip_sidecar_names(zip_path)
    except Exception as _e:
        raise ValueError(
            "could not read signature sidecars for %r: %s (refusing extract)"
            % (artifact_name, _e))
    _expected = {}
    _farm = os.environ.get("NIXON_FARM_ID", "").strip()
    if _farm:
        _expected["farm"] = _farm
    _pinned = _as.resolve_ed25519_public_keys()
    if sign_key is not None or _pinned:
        if _names:
            try:
                _n = _as.verify_zip_sidecars(zip_path, sign_key, _expected or None)
            except Exception as _e:
                try:
                    os.remove(zip_path)
                except OSError:
                    pass
                raise ValueError(
                    "artifact signature mismatch for %r: %s (refusing extract)"
                    % (artifact_name, _e))
            print("    [+] Signatures verified (%d) for: %s" % (_n, artifact_name))
            return True
        # LA-1260: verification key material IS configured, so verification
        # was expected -- a farm omitting sidecars is evading the gate, not
        # downgrading.  Refuse extraction.
        _log.warning("ARTIFACT-AUTH: no signature sidecars for %r but "
                     "verification key material is configured -- REFUSING "
                     "extraction: unsigned artifacts must not pass a gate "
                     "that expects signatures.", artifact_name)
        print("    [!] ARTIFACT-AUTH: %s carries no signatures but a key is "
              "configured -- extraction REFUSED (see log)." % artifact_name)
        raise ValueError(
            "artifact %r carries no signature sidecars but verification "
            "key material is configured (refusing extract)" % (artifact_name,))
    if _names:
        _log.warning("ARTIFACT-AUTH: %d signature sidecar(s) present for %r "
                     "but no signing key configured (NIXON_ARTIFACT_KEY_HEX / "
                     "NIXON_SIGN_KEY / %s) — REFUSING extraction: an "
                     "unverified artifact with signature sidecars must not "
                     "be trusted. Set a key to enforce.", len(_names),
                     artifact_name, _as.ED25519_PUBLIC_KEY_ENV)
        print("    [!] ARTIFACT-AUTH: signatures present for %s but no key "
              "configured — extraction REFUSED (see log)." % artifact_name)
        raise ValueError(
            "artifact %r carries signature sidecars but no verification key "
            "is configured (refusing extract)" % (artifact_name,))
    # LA-1260: the "auditable downgrade" was the bypass itself -- unsigned
    # executables extracted with only a log line.  Executable artifacts
    # from a remote farm must never extract unverified; operators running
    # unsigned farms must deploy keys (Ed25519 generation is trivial).
    _log.warning("ARTIFACT-AUTH: no signing key configured "
                 "(NIXON_ARTIFACT_KEY_HEX / NIXON_SIGN_KEY) and no "
                 "signatures present for %r — REFUSING extraction: "
                 "unverified farm executables must not run. Configure a "
                 "signing key and sign farm artifacts to enable.",
                 artifact_name)
    print("    [!] ARTIFACT-AUTH: %s is unsigned and no key is configured "
          "-- extraction REFUSED (see log)." % artifact_name)
    raise ValueError(
        "artifact %r is unsigned and no verification key is configured "
        "(refusing extract)" % (artifact_name,))
#: Modules the farm driver imports at module scope. The runner only receives the
#: files uploaded to the farm repo, so EVERY name here must be uploaded before
#: the workflow is dispatched. This list exists because that coupling has
#: already failed silently once: the driver imported ``c_transform`` but the
#: legacy ``build-farm`` CLI path uploaded only the payload, so the runner died
#: on ``ImportError`` and the whole C-transform layer was skipped on those
#: builds. ``native_harden`` (added for §3 header verification) would have
#: failed the same way. ``farm_driver_dependencies`` resolves each one to a path
#: so the upload sites cannot forget.
FARM_DRIVER_MODULES = ("c_transform", "native_harden", "authenticode")

#: DATA files the driver needs on the runner, as (remote_name, repo-relative
#: path or None when platform-specific). Kept separate from the module list
#: because these are not imports: the driver references them by path in the
#: Extension sources, so a missing file degrades the artefact silently instead
#: of raising ImportError.
#:
#: `native/pe_load_config.c` is what turns the Windows CFG flag into a
#: mechanism (measured: 288-byte load config, GuardFlags 0x100). Without it the
#: object keeps the bit and loses the enforcement, and the attestation reports
#: `inert: ['cfg']`. Uploading it is therefore not optional for a Windows
#: runner that wants CFG.
FARM_DRIVER_DATA = (
    # Hash-locked build tools. The generated workflow installs through this
    # file with --require-hashes; uploading it is part of the supply-chain
    # control rather than a convenience copy.
    ("requirements-farm.lock", "requirements-farm.lock"),
    # Exact-byte attestation across OS runners. Without this file a Windows
    # checkout can convert payload.py to CRLF, so the runner honestly attests
    # different bytes from the controller upload and the build must fail.
    (".gitattributes", "scripts/farm.gitattributes"),
    ("pe_load_config.c", "native/pe_load_config.c"),
    # CET ISOLATION PROBE (review register, P1: "enable and verify CET
    # compatibility on the actual Windows farm artifact"). The farm .pyd
    # measured DllCharacteristics 0x4160 -- /CETCOMPAT did NOT set the
    # CET_COMPAT bit under MSVC link.exe, while the lld-link probe DID set
    # it (0xC160). Compiling this probe on the SAME runner with the SAME
    # cl.exe/link.exe and parsing its DllCharacteristics isolates whether the
    # flag is honored for an EXE and not a DLL, dropped for extension-style
    # links, or something else -- instead of leaving the difference guessed.
    ("cfg_msvc_probe.c", "tests/fixtures/cfg_msvc_probe.c"),
)


def _repo_root():
    """Repository root, from this file's location (``obfuscator/core/utils.py``)."""
    return os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))


def farm_driver_dependencies():
    """``[(remote_name, local_path), ...]`` the driver needs on the runner.

    Returned even when a file is missing so the caller can report which one,
    rather than silently uploading a smaller set (a partial upload is exactly
    the failure mode this function exists to prevent). Use
    :func:`missing_farm_dependencies` to check before dispatching.
    """
    root = _repo_root()
    found = []
    for name in FARM_DRIVER_MODULES:
        candidates = (os.path.join(root, "scripts", name + ".py"),
                      os.path.join(root, "obfuscator", name + ".py"))
        # Prefer the first candidate that EXISTS; fall back to the first
        # candidate only when none does, so the "missing" report names a path
        # the operator should have created rather than an artefact of ordering.
        chosen = next((p for p in candidates if os.path.exists(p)), candidates[0])
        found.append((name + ".py", chosen))
    for remote, relative in FARM_DRIVER_DATA:
        found.append((remote, os.path.join(root, relative)))
    return found


def missing_farm_dependencies():
    """Local paths the driver imports that do not exist (empty when complete)."""
    return [path for _remote, path in farm_driver_dependencies()
            if not os.path.exists(path)]




def _render_farm_template(farm, payload_filename):
    """Render farm workflow text without performing the GitHub upload.

    ``create_workflow`` normally writes the rendered YAML into the farm repo.
    The inspection helpers need the bytes, not the side effect; patching the
    requests verbs here keeps renderer tests hermetic and avoids turning every
    static inspection into a network-dependent test.
    """
    import requests
    from unittest.mock import patch

    class _Resp:
        status_code = 404
        text = "render-only"
        def json(self):
            return {}

    class _PutResp(_Resp):
        status_code = 201

    try:
        with patch.object(requests, "get", return_value=_Resp()),                 patch.object(requests, "put", return_value=_PutResp()):
            farm.create_workflow(payload_filename)
    except Exception:
        pass

def render_farm_driver(payload_filename="payload.py"):
    """Return the driver text the farm workflow embeds, for inspection.

    `create_workflow` builds this as an f-string inside a method, which makes
    it awkward to read from a test (and `eval` on generated source is the wrong
    tool). This renders the same template through the class, so a test can
    compile it and assert the attestation fields are present before a real farm
    run -- the f-string context has already produced two syntax bugs, where
    literal braces were read as format specifiers.
    """
    farm = object.__new__(GitHubBuildFarm)
    farm.token = ""
    farm.tor_proxy = None
    farm.proxies = None
    farm.headers = {}
    farm.base_url = "https://api.github.com"
    farm.repo_name = "inspect"
    farm.username = "inspect"
    _render_farm_template(farm, payload_filename)
    return getattr(farm, "_nx_last_driver", "")


def render_farm_yaml(payload_filename="payload.py"):
    """Return the workflow YAML the controller would upload, for inspection.

    Same trick as render_farm_driver: no token, no network. The YAML is where
    the RUNNER-side environment lives (the matrix, the env block, artifact
    names), so a test can assert what a job will see before dispatching one.
    """
    farm = object.__new__(GitHubBuildFarm)
    farm.token = ""
    farm.tor_proxy = None
    farm.proxies = None
    farm.headers = {}
    farm.base_url = "https://api.github.com"
    farm.repo_name = "inspect"
    farm.username = "inspect"
    _render_farm_template(farm, payload_filename)
    return getattr(farm, "_nx_last_yaml", "") or ""


class GitHubBuildFarm:
    def __init__(self,token, use_tor=False, tor_proxy=None):
        self.token=token
        self.tor_proxy = resolve_tor_proxy(tor_proxy) if use_tor else None
        self.proxies=tor_proxies(tor_proxy) if use_tor else None
        self.headers={"Authorization":f"token {token}","Accept":"application/vnd.github.v3+json"}
        self.base_url="https://api.github.com"
        # Line audit LA-204: the Tor path used to rewrite this to
        # ``https://<doh-resolved-ip>`` — which could never establish a valid
        # TLS connection (GitHub's certificate is not valid for a bare IP),
        # leaked the DoH query itself OUTSIDE the Tor transport, and was
        # redundant from the start: ``tor_proxies`` uses ``socks5h://``, so
        # the Tor exit node already performs DNS resolution remotely, which
        # is precisely the privacy property the DoH detour was meant to buy.
        # The base URL therefore stays the real hostname in every mode.
        if use_tor:
            print(" [*] [Tor] DNS resolution delegated to the Tor exit node "
                  "(socks5h) — no local or plaintext-third-party lookup")
        self.repo_name="nixon-build-farm-native"
        self.username=self._get_username()
    def _get_username(self):
        # Resilient, like the removed Nuitka farm's version was: the username
        # only names the disposable build repo, so an auth failure here must
        # not sys.exit(1) before the actual farm calls have had their say --
        # the farm tests construct this class against a fully rate-limited
        # fake, and the real build fails loudly enough on its own.
        try:
            import requests
            r=requests.get(f"{self.base_url}/user",headers=self.headers,proxies=self.proxies,verify=True, timeout=_GITHUB_REQUEST_TIMEOUT)
            r.raise_for_status()
            return r.json()['login']
        except Exception as e:
            print(f" [!] GitHub Auth Failed: {e}")
            return "unknown"
    def create_disposable_repo(self):
        print(f"\n [*] [Cloud] Ensuring private repo exists: {self.repo_name}...")
        import requests
        repo_url=f"{self.base_url}/repos/{self.username}/{self.repo_name}"
        # Do not POST a creation request when the reusable private farm repo
        # already exists. Repository creation is aggressively secondary-rate-
        # limited by GitHub; repeated builds otherwise fail before reaching an
        # otherwise usable repo.
        try:
            existing=requests.get(repo_url,headers=self.headers,proxies=self.proxies,verify=True, timeout=_GITHUB_REQUEST_TIMEOUT)
            if getattr(existing,'status_code',None)==200:
                want_private = os.environ.get("NIXON_FARM_REPO_PUBLIC") != "1"
                try:
                    is_private = bool(existing.json().get("private", True))
                except Exception:
                    is_private = True
                if is_private != want_private:
                    requests.patch(repo_url,headers=self.headers,json={"private":want_private},proxies=self.proxies,verify=True, timeout=_GITHUB_REQUEST_TIMEOUT)
                return True
        except Exception:
            pass
        # Visibility: private by default — the uploaded payload is sensitive
        # in general. Operators may deliberately choose a public repo with
        # NIXON_FARM_REPO_PUBLIC=1 (public repos consume no private Actions
        # minutes); that exposes the payload for the build's lifetime, so it
        # is an explicit env opt-in with a loud warning, never the default.
        _public = os.environ.get("NIXON_FARM_REPO_PUBLIC") == "1"
        if _public:
            print(" [!] [Cloud] NIXON_FARM_REPO_PUBLIC=1: farm repo will be PUBLIC — "
                  "payload material is world-visible until the disposable repo is deleted")
        data={"name":self.repo_name,"private":not _public,"auto_init":True}
        r=requests.post(f"{self.base_url}/user/repos",headers=self.headers,json=data,proxies=self.proxies,verify=True, timeout=_GITHUB_REQUEST_TIMEOUT)
        if r.status_code==201:
            return True
        if r.status_code==422:
            # 422 is evidence only of a validation failure, not necessarily of
            # existence. Confirm the exact repository before treating it as usable.
            try:
                confirm=requests.get(repo_url,headers=self.headers,proxies=self.proxies,verify=True, timeout=_GITHUB_REQUEST_TIMEOUT)
                if getattr(confirm,'status_code',None)==200:
                    return True
            except Exception:
                pass
        print(f" [!] Repo creation failed: {r.text}")
        return False
    def delete_repo(self):
        """Delete the build repo. Returns True when it is gone (or absent).

        The disposable farm repository contains the uploaded payload source.
        Cloud builds therefore delete it by default after use; retention is an
        explicit debugging opt-in rather than the normal confidentiality
        boundary.
        """
        import requests
        url = f"{self.base_url}/repos/{self.username}/{self.repo_name}"
        try:
            r = requests.delete(url, headers=self.headers,
                                proxies=self.proxies, verify=True,
                                timeout=_GITHUB_REQUEST_TIMEOUT)
        except Exception as exc:
            print(f" [!] Repo delete failed: {exc}")
            return False
        if r.status_code in (204, 404):
            print(f"    [+] Build repo deleted: {self.repo_name}")
            return True
        print(f" [!] Repo delete returned {r.status_code}: {r.text[:160]}")
        return False
    def upload_file(self,local_path,remote_name):
        import requests
        with open(local_path,"rb")as f:content=base64.b64encode(f.read()).decode()
        url=f"{self.base_url}/repos/{self.username}/{self.repo_name}/contents/{remote_name}"
        data={"message":f"Upload {remote_name}","content":content}
        # GitHub's contents API requires the CURRENT blob sha to UPDATE an
        # existing file; without it every re-upload returns
        # 422 "sha wasn't supplied".  The farm repo is auto_init=True and
        # reused across builds, so on the SECOND build every upload failed
        # and the farm silently degraded to bytecode (caught by the live
        # ABSOLUTE run, 2026-11-18).  Probe first; create (no sha) or update.
        try:
            _get = requests.get(url, headers=self.headers, proxies=self.proxies,
                                verify=True, timeout=_GITHUB_REQUEST_TIMEOUT)
            if getattr(_get, 'status_code', None) == 200:
                _sha = (_get.json() or {}).get('sha')
                if _sha:
                    data['sha'] = _sha
        except Exception:
            pass
        r=requests.put(url,headers=self.headers,json=data,proxies=self.proxies,verify=True, timeout=_GITHUB_REQUEST_TIMEOUT)
        # Rate-limit resilience: wait out the server's Retry-After and retry
        # once (ported from the removed Nuitka farm).
        if getattr(r, 'status_code', None) == 429:
            time.sleep(_github_retry_after(r))
            r=requests.put(url,headers=self.headers,json=data,proxies=self.proxies,verify=True, timeout=_GITHUB_REQUEST_TIMEOUT)
        try:
            r.raise_for_status()
        except Exception:
            print(f" [!] Upload failed: {getattr(r, 'status_code', '?')} {getattr(r, 'text', '')}")
            return False
        # Artifact-authenticity (ADR-0005, opportunistic): operator-side
        # upload can access the env key, so attach a metadata-bound
        # <remote_name>.sig.json sidecar when configured. Best-effort —
        # never fails the upload. Absent key → logged + proceed unsigned.
        # An Ed25519 private key is preferred: a verifier holding only
        # the public key can check the artifact but cannot mint one.
        try:
            _skey = _artifact_sign_key()
            try:
                from scripts.artifact_sign import sign_artifact_auto as _sa, default_metadata as _dm
                import json as _json
                _sig = _sa(local_path, _skey, _dm(extra={"file": remote_name}))
                if _sig is None:
                    raise RuntimeError("no signing key")
                _scontent = base64.b64encode(_json.dumps(_sig, sort_keys=True).encode()).decode()
                _surl = f"{self.base_url}/repos/{self.username}/{self.repo_name}/contents/{remote_name}.sig.json"
                try:
                    _get = requests.get(_surl, headers=self.headers, proxies=self.proxies, verify=True, timeout=30)
                    _sdata = {"message": f"Upload {remote_name}.sig.json", "content": _scontent}
                    if _get.status_code == 200:
                        _sha = _get.json().get("sha")
                        if _sha: _sdata["sha"] = _sha
                    _sr = requests.put(_surl, headers=self.headers, json=_sdata, proxies=self.proxies, verify=True, timeout=60)
                    if _sr.status_code in [200, 201]:
                        print(f"    [+] Signature sidecar uploaded: {remote_name}.sig.json")
                    else:
                        print(f"    [!] Sidecar upload skipped ({_sr.status_code}, non-fatal)")
                except Exception as _se:
                    print(f"    [!] Sidecar upload skipped (non-fatal): {_se}")
            except Exception as _se:
                print(f"    [!] Sidecar signing skipped (non-fatal): {_se}")
        except Exception as _se:
            print(f"    [!] Sidecar step skipped (non-fatal): {_se}")
        return True
    def create_workflow(self, payload_filename):
        import re as _re
        import os as _os
        payload_filename = _os.path.basename(payload_filename or "")
        if not _re.match(r'^[a-zA-Z0-9_.-]+\.py$', payload_filename):
            payload_filename = "payload.py"
        # The driver applies the SAME C transform layer the local build does
        # (c_transform.py is uploaded beside payload.py by the caller): the
        # per-OS blobs must not be weaker than the local .so.  Seed derives
        # from the payload, so all three OS builds share one transform.
        # No braces in the driver: the workflow embeds it in an f-string
        # with doubled braces.
        script_content = f"""
import os, sys, hashlib, secrets
import time as _time
import platform as _platform
sys.path.insert(0, os.getcwd())
# UTF-8 EVERYWHERE (measured 2026-11-20 on the farm runners). With
# --transforms + unicode_ids the payload carries non-ASCII identifiers, and
# Cython's C emission went through a latin-1 stream on the runner:
#
#   UnicodeEncodeError: 'latin-1' codec can't encode characters in
#   position 124044-124049: ordinal not in range(256)
#
# Locally this never happened because the host locale is UTF-8 and Cython's
# generated C mangles identifiers to ASCII; on ubuntu-latest/macos-latest the
# locale is C.UTF-8 but the PYTHONIOENCODING fallback differs per runner.
# Pin both here, before anything else touches the filesystem, so the
# transform, Cython and setuptools all read and write UTF-8.
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
os.environ.setdefault("PYTHONUTF8", "1")
os.environ.setdefault("LC_ALL", "C.UTF-8")
os.environ.setdefault("LANG", "C.UTF-8")
# 1. Cython: payload.py -> payload.c (transpile only)
from Cython.Build import cythonize
from setuptools import Extension
cythonize([Extension("payload", ["{payload_filename}"])], language_level=3)

# PE LOAD CONFIG (review §3, measured 2026-11-19). A Windows link with
# /GUARD:CF (or -guard:cf) sets DllCharacteristics bit 0x4000 but, without a
# `_load_config_used` symbol, warns
#
#     warning: Control Flow Guard is enabled but '_load_config_used' is missing
#
# and emits an EMPTY load-config directory, so Windows has nothing to enforce
# and the bit is a declaration. `native/pe_load_config.c` supplies the
# structure; adding it to the extension's sources makes the linker emit
# IMAGE_LOAD_CONFIG_DIRECTORY64 with GuardFlags set.
#
# Measured: with the file, load config = 288 bytes and GuardFlags = 0x100
# (CF_INSTRUMENTED). Without it, empty. The runner's attestation records
# `hardening_verdict`, and native_harden.check distinguishes:
#   bit only                      -> inert: ['cfg']                 (FAILS)
#   bit + config, no func table   -> partial: ['cfg_no_function_table']
#   bit + config + func table     -> full CFG
#
# If the file is absent the build still proceeds: a runner without it gets the
# inert case, which is REPORTED rather than silently accepted.
#
# The runner receives this file at the REPO ROOT under its basename (see
# FARM_DRIVER_DATA in obfuscator/core/utils.py), so the path here is relative to
# the working directory, not to the package.
_plc_src = "pe_load_config.c"
_extra_sources = []
# UNDER REAL MSVC, DO NOT SHIP A HAND-WRITTEN LOAD CONFIG (measured
# 2026-11-20). `_load_config_used` is what lets a clang-cl/lld-link build set
# CF_INSTRUMENTED in the first place. But it is ALSO what blocks
# CF_FUNCTION_TABLE_PRESENT: the linker only fills GuardCFFunctionTable /
# GuardCFFunctionCount / GuardFlags when IT emits the structure, and it only
# does that when the CRT's guard symbols (__guard_fids_table,
# __guard_check_icall_fptr) are linked and no user structure shadows them.
#
# Real cl.exe links libcmt, which defines those symbols. So on a genuine MSVC
# build the correct thing is to supply NO `_load_config_used` and let the CRT
# provide the complete structure with the function table. Our file stays for
# the clang-cl/mingw case, where nothing else would emit one.
#
# The driver decides from the same CC detection the flag selection uses.
_use_plc = (os.environ.get("NIXON_MSVC_LOAD_CONFIG", "0") == "1")
if _platform.system().lower().startswith("win") and os.path.isfile(_plc_src) and _use_plc:
    _extra_sources = [_plc_src]
    print("PE load-config: including hand-written", _plc_src)
elif _platform.system().lower().startswith("win"):
    print("PE load-config: omitted (letting the CRT emit the full structure)")
else:
    print("PE load-config: not present or not applicable on this runner")
# 2. The C transform layer, same as the local native build.
# SEED SEPARATION (review §5, 2026-11-18): this used to be
# sha256(payload bytes), which is REPRODUCIBLE -- fine for a rebuild of the
# same target, but it meant all three OS runners drew IDENTICAL transform
# choices, so one analysis of the linux blob predicted the windows and mac
# layouts. A reproducible seed and an anti-correlation seed are different
# requirements and are now derived separately:
#   * _repro_seed  -> logged, stable for the same payload (audit trail);
#   * _divers_seed -> the transform seed, salted with per-runner entropy so
#                      each platform gets its own polymorphic sequence.
# Matrix builds are separate machines, so os.urandom differs per runner and
# the three blobs no longer share a structure. Set NIXON_REPRODUCIBLE=1 to
# pin the old behaviour when bit-identical rebuilds are wanted.
import c_transform, os as _os
_payload_bytes = open("{payload_filename}", "rb").read()
_repro_seed = hashlib.sha256(_payload_bytes).digest()
print("repro seed:", _repro_seed.hex())
if _os.environ.get("NIXON_REPRODUCIBLE"):
    _divers_seed = _repro_seed
    print("C transform seed: REPRODUCIBLE (NIXON_REPRODUCIBLE=1)")
else:
    # os.uname() IS POSIX-ONLY (measured 2026-11-20). The Windows runner died
    # here with "module 'os' has no attribute 'uname'", which is why the farm
    # could never produce a windows .pyd: every Windows job failed before the
    # compile step, not at it. platform.machine() is portable and gives the
    # same per-architecture salt this line wants.
    try:
        import platform as _plat
        _machine = (_plat.machine() or "unknown").encode()
    except Exception:
        _machine = b"unknown"
    _divers_seed = hashlib.sha256(
        _repro_seed + _os.urandom(32) + _machine
    ).digest()
    print("C transform seed: DIVERSIFIED", _divers_seed.hex()[:16])
_res = c_transform.transform_file("payload.c", _divers_seed)
print("C transform:", _res.transforms_applied)
# Strip the Cython metadata comment block before compiling. It is pure
# metadata (JSON inside a C comment) and MSVC rejected it as code --
# C2449 "found an open brace at file scope" on line 7 and C4138
# "comment terminator found outside of comment" on line 37. gcc and clang
# accept it; MSVC does not; nothing needs it to compile.
try:
    _txt = open("payload.c", encoding="utf-8", errors="replace").read()
    _a = _txt.find("/* BEGIN: Cython Metadata")
    _b = _txt.find("END: Cython Metadata */")
    if _a >= 0 and _b > _a:
        _end = _b + len("END: Cython Metadata */")
        with open("payload.c", "w", encoding="utf-8") as _mw:
            _mw.write(_txt[:_a] + _txt[_end:])
        print("stripped Cython metadata block (MSVC compatibility)")
except Exception as _strip_exc:
    print("metadata strip skipped:", _strip_exc)
# 3. Compile the TRANSFORMED C into the per-OS native blob.
# PLATFORM HARDENING (review §3). The review's own constraint is "don't blindly
# enable every flag -- verify the resulting binary with platform-native
# inspection tools". So the flags below are emitted AND the object they produce
# is parsed afterwards (step 5): a flag the toolchain ignored shows up as
# applied:false in the attestation instead of as a reassuring log line.
#
# windows: /DYNAMICBASE (ASLR), /NXCOMPAT (DEP), /GUARD:CF (CFG),
#          /CETCOMPAT (CET where supported), /HIGHENTROPYVA, /GS.
#          These are MSVC names and ONLY MSVC accepts them. Measured on
#          2026-11-19 with x86_64-w64-mingw32-gcc 14.2 (a real object, not a
#          guess):
#              gcc: error: unrecognized command-line option '-NXCOMPAT'
#          so an earlier "-" + MSVC-name list made the mingw build FAIL to
#          compile -- hardening that breaks the build is not hardening. mingw
#          therefore gets the --dynamicbase/--nxcompat/--high-entropy-va link
#          flags it does implement. It has no Control Flow Guard (GNU ld 2.44
#          has no such option; lld-link only), so CFG is reported as
#          `unavailable` for that toolchain instead of being demanded.
# macOS:   -fPIE -pie (MH_PIE), -fstack-protector-strong, and a version-min so
#          Hardened Runtime is available. Hardened Runtime and library
#          validation live in the CODE SIGNATURE, not the compiler flags, so
#          they are only present if the operator signs; the attestation reports
#          what the signature actually says.
import sys as _hsys
_extra_cc = []
_extra_ld = []
_toolchain = ""
if _hsys.platform.startswith("win"):
    # WHICH COMPILER IS THIS, REALLY? (measured 2026-11-20 on the Windows
    # runner.) The check used to be "VSCMD_ARG_TGT_ARCH is set" -- which is
    # true only inside a Developer Command Prompt. GitHub's windows-latest
    # runner does NOT set it; setuptools finds MSVC through vswhere instead.
    # So the driver took the MINGW branch and passed gcc flags to cl.exe:
    #
    #   cl : Command line warning D9002 : ignoring unknown option
    #        '-fstack-protector-strong'
    #
    # which is wasteful and, on a stricter CL, fatal. Distutils records the
    # compiler it will actually use in CC; trust that instead, and fall back to
    # the environment when it is absent.
    _cc_hint = ""
    try:
        import distutils.sysconfig as _dsc
        _cc_hint = (_dsc.get_config_var("CC") or "").strip().lower()
    except Exception:
        _cc_hint = ""
    if not _cc_hint:
        _cc_hint = (_os.environ.get("CC") or "").strip().lower()
    # BASENAME WITHOUT A LITERAL BACKSLASH OR A SPLIT (measured 2026-11-20,
    # second attempt). The driver is embedded in an f-string, so a backslash
    # escape is consumed at render time: `split("\\")` reached the runner as
    # `split("\")` -- an unterminated string literal -- and every job died at
    # import. Avoid both the escape and a split: take the last path component
    # with rsplit on each separator that is written as a character, and strip
    # the .exe suffix with replace, which needs no escaping at all.
    _tail = _cc_hint
    for _sep in ("/", chr(92)):
        if _sep in _tail:
            _tail = _tail.rsplit(_sep, 1)[-1]
    _base = _tail.replace(".exe", "").strip()
    # MSVC IS THE DEFAULT ON WINDOWS (measured 2026-11-21, run 44851032002).
    # The detection above still mis-labelled the windows-latest job as gcc:
    # Windows CPython records NO CC in sysconfig at all (get_config_var("CC")
    # is None there, unlike Linux), VSCMD_ARG_TGT_ARCH is unset outside a
    # Developer Command Prompt, and the job sets no CC. Every guard fell
    # through, _msvc went False, and the driver shipped GCC FLAGS TO MSVC:
    #
    #   cl    : warning D9002 : ignoring unknown option
    #           '-fstack-protector-strong'
    #   LINK  : warning LNK4044: unrecognized option '/Wl,--dynamicbase'
    #           (and --high-entropy-va, --nxcompat)
    #
    # /GUARD:CF was therefore never on the link line, the .pyd shipped with
    # GuardFlags 0x100 and no function table, and the new CFG gate did not
    # fire -- correctly, because the toolchain LABEL was "gcc" while the
    # actual linker was MSVC link.exe 14.52.37025. Two wrongs made a right
    # label for three runs.
    #
    # The inference that matches what setuptools actually does on this
    # platform: on Windows the extension is built by MSVC unless the operator
    # EXPLICITLY named a GNU toolchain (CC=gcc / mingw / clang). Defaulting to
    # the linker the runner image provably uses (the log names link.exe) is
    # the same "trust what will actually run" rule the CC read was meant to
    # implement.
    _gnu_on_windows = any(_g in _base for _g in ("gcc", "mingw", "clang", "g++"))
    _msvc = (not _gnu_on_windows) or _base == "cl" or (
        bool(_os.environ.get("VSCMD_ARG_TGT_ARCH")) or (
            _cc_hint.startswith("cl ") and not _cc_hint.startswith("clang")))
    if _msvc:
        _toolchain = "msvc"
        # COMPILE-ONLY FLAGS (measured 2026-11-21, run 44851987321). The
        # previous list carried /DYNAMICBASE /NXCOMPAT /GUARD:CF /CETCOMPAT
        # /HIGHENTROPYVA as compile args, and cl.exe rejected the first run
        # that actually reached it:
        #
        #   cl : Command line error D8021 : invalid numeric argument
        #        '/HIGHENTROPYVA'
        #
        # Those are LINKER options: /GS (stack buffers) and the /wd silencers
        # are compile-side; /guard:cf IS valid at compile time but belongs
        # there in its lowercase compile spelling (the linker spelling
        # /GUARD:CF stays in _extra_ld below). ASLR/DEP/CFG-table/CET are set
        # by link.exe, which is where they now travel.
        _extra_cc = ["/GS", "/wd4244", "/wd4127", "/guard:cf"]
        # THE LINKER FLAG GOES IN extra_link_args (measured 2026-11-21).
        #
        # Two earlier attempts were recorded as failures: os.environ["LDFLAGS"]
        # and extra_link_args, with the job log showing a link line that carried
        # /DLL and no /GUARD:CF. Reading the INSTALLED toolchain rather than
        # guessing a third time:
        #
        #   setuptools/_distutils/compilers/C/msvc.py:link() builds
        #       ld_args = ldflags + lib_opts + export_opts + objects + /OUT:
        #   then does
        #       if extra_postargs: ld_args.extend(extra_postargs)
        #
        #   and build_ext.build_extension() passes
        #       extra_postargs = ext.extra_link_args or []
        #
        # So extra_link_args IS forwarded verbatim to link.exe. What is NOT
        # read is LDFLAGS: the MSVC compiler class never mentions that variable
        # (no hits for it in msvc.py), so the environment route could never
        # have worked on this toolchain -- the flag was set and silently
        # discarded.
        #
        # The extra_link_args attempt then failed for a simpler reason: this
        # branch hard-coded _extra_ld = [], so the list was already empty by
        # the time Extension() received it.
        #
        # LINK-SIDE HARDENING, ON THE LINK LINE (measured 2026-11-21).
        # /GUARD:CF is what makes link.exe reserve the guard function table
        # and set CF_FUNCTION_TABLE_PRESENT (0x400); /DYNAMICBASE /NXCOMPAT
        # /HIGHENTROPYVA are ASLR/DEP/HEASLR; /CETCOMPAT requests CET. The
        # LDFLAGS write stays only for any subprocess that re-reads it -- the
        # compiler class itself never consults it.
        _os.environ["LDFLAGS"] = ("/GUARD:CF /DYNAMICBASE /NXCOMPAT "
                                  "/CETCOMPAT /HIGHENTROPYVA")
        _extra_ld = ["/GUARD:CF", "/DYNAMICBASE", "/NXCOMPAT",
                     "/CETCOMPAT", "/HIGHENTROPYVA"]
    else:
        _toolchain = "gcc"
        _extra_cc = ["-fstack-protector-strong"]
        _extra_ld = ["-Wl,--dynamicbase", "-Wl,--high-entropy-va",
                     "-Wl,--nxcompat"]
elif _hsys.platform == "darwin":
    _toolchain = "clang"
    _extra_cc = ["-fPIE", "-fstack-protector-strong",
                 "-mmacosx-version-min=10.15"]
    _extra_ld = ["-pie", "-Wl,-dead_strip"]
else:
    _toolchain = "gcc"
    # -fPIC, NOT -fPIE (measured 2026-11-20, ubuntu runner). The compile flag
    # used to be -fPIE, which emits R_X86_64_PC32 relocations that a SHARED
    # OBJECT cannot use:
    #
    #   relocation R_X86_64_PC32 against undefined symbol `_Py_NoneStruct'
    #   can not be used when making a shared object; recompile with -fPIC
    #
    # -fPIE is for executables. This is the same correction the LOCAL build
    # already carries (see the -fPIC note in build_local_cython); the farm
    # driver never received it, which is why only the Linux job failed.
    _extra_cc = ["-fPIC", "-fstack-protector-strong"]
    # BIND-NOW IS NOT PASSED HERE (measured 2026-11-20). This used to include
    # -Wl,-z,now, which setuptools' own -Wl,-Bsymbolic-functions turns into a
    # hard link failure:
    #
    #   /usr/bin/ld: payload.o: warning: relocation against
    #   `PyExc_SystemError' in read-only section `.text'
    #   /usr/bin/ld: final link failed: bad value
    #
    # The LOCAL build hit this exact combination and removed it (see the
    # "NO SECOND COMPILE" note in build_local_cython: setuptools adds
    # -Bsymbolic-functions, and with -z now that relocated a PyExc_* symbol
    # into .text and killed the link, silently degrading every native build to
    # the bytecode fallback). The farm driver kept the flag, so every farm
    # build failed at the compile step and the controller shipped a
    # single-OS artefact -- found by running the farm from current HEAD and
    # reading the failed run's log, not by assuming the two paths agreed.
    #
    # RELRO on the other hand is preserved: partial RELRO is the default for
    # shared objects, and it does not interact with -Bsymbolic-functions.
    # NO -pie ON A SHARED OBJECT (measured 2026-11-20, ubuntu runner).
    # The link line used to end with `-pie`, and with `-shared` already
    # present gcc treated the object as an executable-style PIE. The result
    # was a .so that did NOT resolve interpreter symbols:
    #
    #   undefined reference to `PyException_SetTraceback'
    #   undefined reference to `PyException_GetTraceback'
    #
    # PIE is an EXECUTABLE property; -fPIE belongs in the compile flags (where
    # it still is) and -pie does not belong on a -shared link at all. RELRO and
    # NX stay, since both are meaningful for shared objects.
    _extra_ld = ["-Wl,-z,relro", "-Wl,-z,noexecstack"]
from setuptools import setup
# 3b. THE LINKER FLAG COMES FROM CPYTHON, NOT FROM US (measured 2026-11-20).
#
# The setuptools build fails on this payload with
#
#   /usr/bin/ld: payload.o: warning: relocation against `PyExc_SystemError'
#   in read-only section `.text'
#   /usr/bin/ld: final link failed: bad value
#
# Root cause found by reading sysconfig on the runner, not by guessing:
# CPython's own LDSHARED already carries -Wl,-Bsymbolic-functions
#
#   LDSHARED = 'x86_64-linux-gnu-gcc -shared -Wl,-O1
#               -Wl,-Bsymbolic-functions -Wl,-z,relro ...'
#
# and setuptools links extensions with that variable. -Bsymbolic-functions
# binds the interpreter's data symbols locally, so a relocation against
# PyExc_SystemError can no longer be resolved once the section is read-only --
# hence "bad value". Removing -z now from OUR flags changed nothing because the
# offending flag was never ours.
#
# The LOCAL build sidesteps this by compiling directly (see "NO SECOND
# COMPILE" in build_local_cython). For the farm the equivalent, without
# bypassing setuptools, is to hand it a sanitised LDSHARED: same compiler,
# same -shared, no -Bsymbolic-functions.
#
# SETTING os.environ IS NOT ENOUGH (measured 2026-11-20, on the runner).
# sysconfig reads _CONFIG_VARS once at import and caches it, so an environment
# change after import is invisible to distutils -- the first attempt at this
# fix wrote os.environ["LDSHARED"] and the farm failed with exactly the same
# undefined-reference errors. The cached dict has to be mutated in place, and
# BOTH sysconfig and distutils' own copy (they are the same object on CPython,
# but _sysconfigdata names differ across versions) are updated defensively.
try:
    import sysconfig as _scfg
    import os as _oscfg
    _ldshared = _scfg.get_config_var("LDSHARED") or ""
    if "-Bsymbolic-functions" in _ldshared:
        _clean = _ldshared.replace("-Wl,-Bsymbolic-functions", "")
        _clean = " ".join(_clean.split())
        # -shared MUST SURVIVE (measured 2026-11-20 on the ubuntu runner).
        # Stripping the flag left a line that distutils used to LINK AN
        # EXECUTABLE -- the job failed with "undefined reference to `main'"
        # and "_Py_NoneStruct", which is what you get when a Python extension
        # is linked without -shared. Guard it explicitly rather than trusting
        # the string edit, because each runner's LDSHARED is laid out
        # differently.
        if "-shared" not in _clean:
            _parts = _clean.split()
            _parts.insert(1, "-shared")
            _clean = " ".join(_parts)
        # 1. mutate the cache sysconfig actually consults
        try:
            _scfg._CONFIG_VARS["LDSHARED"] = _clean
        except Exception:
            pass
        # 2. and the distutils-side copy, if a distinct object exists
        try:
            import distutils.sysconfig as _dscfg
            _dscfg.get_config_vars()["LDSHARED"] = _clean
        except Exception:
            pass
        # 3. env too, for any subprocess that re-reads it
        _oscfg.environ["LDSHARED"] = _clean
        print("LDSHARED sanitised (cache + env):", _clean[:120])
    else:
        print("LDSHARED carries no -Bsymbolic-functions: nothing to sanitise")
except Exception as _ldscfg_exc:
    print("LDSHARED sanitisation skipped:", str(_ldscfg_exc)[:120])

setup(
    name='payload',
    ext_modules=[Extension("payload", ["payload.c"] + _extra_sources,
                           extra_compile_args=_extra_cc,
                           extra_link_args=_extra_ld)],
    script_args=['build_ext', '--inplace']
)
# 3c. RUNTIME SMOKE TEST ON THE PRODUCING RUNNER (review register, P0-5 and
# P1-7). A blob that compiles but cannot LOAD on the OS it was built for is
# exactly the silent-fallback class this project keeps finding: the loader
# would decline it and run bytecode, and the only symptom was a warn line.
# The macos job is the one this matters most for -- before this step NOTHING
# ever executed the darwin blob, so "the farm produces a .dylib" carried no
# evidence that the .dylib RUNS on macOS.
#
# The blob is imported under the name its PyInit export declares ("payload")
# via spec_from_file_location, which dlopens it and runs the module init on
# THIS runner's OS and interpreter. The result goes into the attestation, so
# one controller download answers "did all three blobs build AND load AND
# execute their module init on their own platforms" for the SAME revision.
_smoke = dict()
try:
    import importlib.util as _il_spec
    _smoke_blob = None
    for _n in sorted(_os.listdir(".")):
        if _n.startswith("payload") and _n.endswith((".so", ".pyd", ".dylib")):
            _smoke_blob = _n
            break
    if _smoke_blob:
        _smoke_t0 = _time.time()
        try:
            _smoke_spec = _il_spec.spec_from_file_location(
                "payload", _os.path.abspath(_smoke_blob))
            _smoke_mod = _il_spec.module_from_spec(_smoke_spec)
            _smoke_spec.loader.exec_module(_smoke_mod)
            _smoke["loaded"] = True
            _smoke["blob"] = _smoke_blob
            _smoke["seconds"] = round(_time.time() - _smoke_t0, 2)
            print("runtime smoke test:", _smoke_blob, "loads on",
                  _platform.system(), "(%.2fs)" % _smoke["seconds"])
        except Exception as _smoke_exc:
            _smoke["loaded"] = False
            _smoke["blob"] = _smoke_blob
            _smoke["error"] = "%s: %s" % (type(_smoke_exc).__name__,
                                          str(_smoke_exc)[:200])
            print("runtime smoke test FAILED for", _smoke_blob, "->",
                  _smoke["error"])
    else:
        _smoke["loaded"] = False
        _smoke["error"] = "no blob produced; nothing to smoke-test"
        print("runtime smoke test skipped: no blob")
except Exception as _smoke_outer:
    _smoke["loaded"] = False
    _smoke["error"] = str(_smoke_outer)[:200]
# 3d. CET ISOLATION PROBE (windows only; review register P1). Compiles the
# uploaded cfg_msvc_probe.c with the SAME compiler and the SAME hardening
# flags the extension uses, then parses the probe's DllCharacteristics. This
# answers, on the runner itself, whether MSVC link.exe honors /CETCOMPAT for
# this toolchain and link style -- the farm .pyd measured GUARD_CF set and
# CET_COMPAT absent, and the difference between "the flag cannot work" and
# "the flag needs a different invocation" is exactly what this probe pins
# down. Non-Windows runners record the probe as not-applicable.
_cet_probe = dict()
try:
    if _hsys.platform.startswith("win") and _toolchain == "msvc" \
            and _os.path.isfile("cfg_msvc_probe.c"):
        import subprocess as _sp_probe
        _probe_obj = "cfg_msvc_probe.obj"
        _probe_exe = "cfg_msvc_probe.exe"
        # LOCATE THE VC TOOLS (measured run 44868235168: `cl` is NOT on the
        # step's PATH -- setuptools finds MSVC through vswhere and builds
        # without activating a Developer prompt, so a bare subprocess call
        # dies with WinError 2). The same machinery setuptools used for the
        # extension build hands back the environment (PATH/INCLUDE/LIB) that
        # reaches cl.exe and link.exe; borrow it instead of re-implementing
        # the discovery.
        _probe_env = dict(_os.environ)
        try:
            # THREE ROUTES, OLDEST-FIRST FALLBACK (measured run
            # 44868599858: the runner's setuptools predates
            # setuptools._distutils.compilers, and cl is not on the ambient
            # PATH). 1) the modern shim module; 2) the legacy
            # distutils._msvccompiler shim (present in every setuptools with
            # the distutils hack); 3) vswhere.exe directly, which is how
            # setuptools itself finds the installation and needs no shim.
            _vc_env = None
            try:
                from setuptools._distutils.compilers.C.msvc import (
                    _get_vc_env as _probe_vc)
                _vc_env = _probe_vc("x86_amd64")
            except Exception:
                pass
            if not _vc_env:
                try:
                    import distutils._msvccompiler as _pvc2
                    _vc_env = _pvc2._get_vc_env("x86_amd64")
                except Exception:
                    pass
            if not _vc_env:
                # NO BACKSLASH LITERALS HERE (measured run 44868914170: the
                # template is an f-string, so a backslash-vee sequence inside
                # 'Installer' + 'vswhere' was consumed as a VERTICAL TAB
                # escape before the raw-string prefix ever applied -- the
                # rendered YAML carried a 0x0B and GitHub rejected the
                # workflow). os.path.join from expandvars parts keeps every
                # separator an os.sep the runner expands.
                _vs_installer = _os.path.join(
                    _os.path.expandvars("%ProgramFiles(x86)%"),
                    "Microsoft Visual Studio", "Installer")
                _vsw = _os.path.join(_vs_installer, "vswhere.exe")
                if _os.path.isfile(_vsw):
                    _vs_r = _sp_probe.run(
                        [_vsw, "-latest", "-products", "*",
                         "-requires", "Microsoft.VisualStudio.Component."
                         "VC.Tools.x86.x64",
                         "-property", "installationPath"],
                        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
                    _vs_root = (_vs_r.stdout or "").strip().splitlines()
                    if _vs_root:
                        import glob as _glob
                        _host = _glob.glob(_os.path.join(
                            _vs_root[0], "VC", "Tools", "MSVC", "*",
                            "bin", "HostX64", "x64"))
                        if _host:
                            _probe_env["PATH"] = _probe_env.get(
                                "PATH", "") + _os.pathsep + _host[0]
                            _vc_env = dict(PATH=_host[0])
            if _vc_env:
                for _k in ("path", "include", "lib"):
                    if _vc_env.get(_k):
                        _probe_env[_k.upper()] = _vc_env[_k]
                # PRINT THE ROUTE OUTCOME (measured run 44869941226: the
                # discovery "succeeded" without actually adding cl to PATH
                # and the failure surfaced only as WinError 2, with no
                # evidence of WHICH route ran).
                print("CET probe: a vc-env route returned; PATH entries:",
                      len(_probe_env.get("PATH", "").split(";")))
            else:
                print("CET probe: all three vc-env routes failed; "
                      "attempting the ambient PATH anyway")
            # Resolve cl.exe through the EXACT environment the subprocess
            # will get, and print the verdict before the call.
            import shutil as _sh_probe
            _cl_resolved = _sh_probe.which("cl.exe",
                                           path=_probe_env.get("PATH", ""))
            print("CET probe: cl.exe resolved to",
                  _cl_resolved or "NOTHING")
            # CALL BY ABSOLUTE PATH (measured run 44870436990: which() FOUND
            # cl.exe through the probe env, yet subprocess still died with
            # WinError 2 -- Windows resolves a bare "cl" against the PARENT's
            # search imagery, not the child env dict. The resolved absolute
            # path needs no search at all. link.exe is resolved the same way
            # because it lives in the same directory.)
            _link_resolved = _sh_probe.which("link.exe",
                                             path=_probe_env.get("PATH", ""))
            if not _cl_resolved or not _link_resolved:
                _cet_probe = dict(built=False,
                                  error="cl/link not resolvable through the "
                                        "vc-env PATH (cl=%s link=%s)"
                                        % (_cl_resolved, _link_resolved))
                print("CET probe DID NOT RUN:", _cet_probe["error"])
            else:
                _r1 = _sp_probe.run([_cl_resolved, "/guard:cf", "/O2", "/c",
                                     "cfg_msvc_probe.c"],
                                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                                    timeout=120, env=_probe_env)
                if _r1.returncode != 0 or not _os.path.isfile(_probe_obj):
                    _cet_probe = dict(built=False,
                                      error="compile failed: " +
                                            (_r1.stderr or "")[-160:])
                    print("CET probe DID NOT COMPILE:",
                          _cet_probe["error"])
                else:
                    _r2 = _sp_probe.run(
                        [_link_resolved, "/GUARD:CF", "/CETCOMPAT",
                         "/DYNAMICBASE", "/NXCOMPAT", "/HIGHENTROPYVA",
                         # ENTRY + SUBSYSTEM ARE REQUIRED (measured run
                         # 44871473330: LNK1561 "entry point must be
                         # defined" -- the probe defines mainCRTStartup
                         # itself and links WITHOUT the CRT, which is the
                         # fixture's documented invocation).
                         "/ENTRY:mainCRTStartup", "/SUBSYSTEM:CONSOLE",
                         "/OUT:" + _probe_exe, _probe_obj],
                        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
                        env=_probe_env)
                    if _r2.returncode == 0 and _os.path.isfile(_probe_exe):
                        import native_harden as _nh_probe
                        _probe_rep = _nh_probe.verify_pe_bytes(
                            open(_probe_exe, "rb").read())
                        # dict(), NOT a brace literal: this driver is embedded
                        # in an f-string and a brace pair is a format
                        # specifier (the third time this trap fired here).
                        #
                        # CET FIELD CORRECTED (second pass, 2026-11-21): the
                        # cet_compat below is read from the DEBUG DIRECTORY's
                        # type-20 extended record (where CET actually lives),
                        # NOT from optional-header 0x8000 (Terminal-Server-
                        # Aware) as the first version of this probe did. The
                        # process shadow-stack policy is recorded beside it,
                        # because module compatibility and the process policy
                        # are related but distinct controls.
                        _cet_probe = dict(
                            built=True,
                            dll_characteristics=_probe_rep.get(
                                "dll_characteristics"),
                            cet_compat=_probe_rep.get("cet_compat"),
                            ex_dllcharacteristics=_probe_rep.get(
                                "ex_dllcharacteristics"),
                            dll_guard_cf=_probe_rep.get("dll_guard_cf"),
                            cfg_guard_flags=_probe_rep.get("cfg_guard_flags"))
                        print("CET probe exe: DllCharacteristics=%s "
                              "ex_chars=%s cet_compat=%s"
                              % (_cet_probe["dll_characteristics"],
                                 _cet_probe["ex_dllcharacteristics"],
                                 _cet_probe["cet_compat"]))
                    else:
                        # BOTH streams printed (measured run 44870998120:
                        # link.exe writes its errors to STDOUT, so a
                        # stderr-only tail printed as empty and the failure
                        # was undiagnosable from the log).
                        _cet_probe = dict(built=False,
                                          error="link failed: stdout=" +
                                                (_r2.stdout or "")[-260:] +
                                                " stderr=" +
                                                (_r2.stderr or "")[-160:])
                        print("CET probe DID NOT LINK:",
                              _cet_probe["error"])
                    # DLL VARIANT FROM THE SAME OBJECT (measured run
                    # 44871940968: the EXE probe carried CET_COMPAT 0x8000
                    # while the farm .pyd measured 0x4160 without it. If the
                    # same object linked as a DLL also lacks the bit, the
                    # conclusion is that MSVC applies /CETCOMPAT to EXE
                    # targets only and CET policy for a .pyd is decided by
                    # the LOADING PROCESS, not the DLL's own header.)
                    _probe_dll = "cfg_msvc_probe_dll.dll"
                    _r3 = _sp_probe.run(
                        [_link_resolved, "/GUARD:CF", "/CETCOMPAT",
                         "/DYNAMICBASE", "/NXCOMPAT", "/HIGHENTROPYVA",
                         "/DLL", "/NOENTRY", "/OUT:" + _probe_dll,
                         _probe_obj],
                        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
                        env=_probe_env)
                    if _r3.returncode == 0 and _os.path.isfile(_probe_dll):
                        import native_harden as _nh_probe
                        _dll_rep = _nh_probe.verify_pe_bytes(
                            open(_probe_dll, "rb").read())
                        _cet_probe["dll_variant_cet_compat"] = \
                            _dll_rep.get("cet_compat")
                        _cet_probe["dll_variant_dll_chars"] = \
                            _dll_rep.get("dll_characteristics")
                        print("CET probe DLL variant: DllCharacteristics=%s "
                              "cet_compat=%s"
                              % (_cet_probe["dll_variant_dll_chars"],
                                 _cet_probe["dll_variant_cet_compat"]))
                    else:
                        _cet_probe["dll_variant_error"] = \
                            (_r3.stdout or _r3.stderr or "")[-160:]
                        print("CET probe DLL variant did not link:",
                              _cet_probe["dll_variant_error"])
        except Exception as _vc_exc:
            print("CET probe: vc-env discovery failed ("
                  + str(_vc_exc)[:120] + "); trying the ambient PATH")
        # PROCESS SHADOW-STACK POLICY (review register, item 5): module
        # compatibility and the process policy are related but DISTINCT — a
        # CET-compatible module does not demonstrate that the host process
        # enabled the mitigation. Query THIS process's user shadow-stack
        # policy (GetProcessMitigationPolicy,
        # PROCESS_MITIGATION_USER_SHADOW_STACK_POLICY) and record it beside
        # the module verdict, so the attestation answers both halves: "is the
        # module marked" AND "is the process policy on".
        if _hsys.platform.startswith("win"):
            try:
                import ctypes as _ct
                _k32 = _ct.windll.kernel32
                _cur = _k32.GetCurrentProcess()
                _pol = _ct.c_ulonglong(0)
                # PROCESS_MITIGATION_USER_SHADOW_STACK_POLICY = 17
                _ok = _k32.GetProcessMitigationPolicy(
                    _ct.c_void_p(_cur), 17,
                    _ct.byref(_pol), _ct.sizeof(_pol))
                _cet_probe["shadow_stack_policy_queried"] = bool(_ok)
                if _ok:
                    _cet_probe["shadow_stack_policy_raw"] = int(_pol.value)
                    # USER_SHADOW_STACK_POLICY bits: 0x1 EnableUserShadowStack,
                    # 0x2 AuditUserShadowStack, 0x4 strict-mode enable,
                    # 0x8 strict-mode audit.
                    _cet_probe["shadow_stack_enabled"] = bool(_pol.value & 0x1)
                    _cet_probe["shadow_stack_strict"] = bool(
                        _pol.value & 0x4)
                    print("CET probe process policy: raw=%#x enabled=%s "
                          "strict=%s" % (_pol.value,
                                         _cet_probe["shadow_stack_enabled"],
                                         _cet_probe["shadow_stack_strict"]))
                else:
                    _cet_probe["shadow_stack_policy_error"] = (
                        "GetProcessMitigationPolicy returned false, "
                        "GetLastError=%d" % (_k32.GetLastError(),))
                    print("CET probe process policy: query failed")
            except Exception as _ssp_exc:
                _cet_probe["shadow_stack_policy_error"] = str(_ssp_exc)[:160]
                print("CET probe process policy: ERROR",
                      _cet_probe["shadow_stack_policy_error"])
    else:
        _cet_probe = dict(built=False,
                          error="not applicable on this runner/toolchain")
        print("CET probe skipped:", _cet_probe["error"])
except Exception as _cet_exc:
    _cet_probe = dict(built=False, error=str(_cet_exc)[:200])
    print("CET probe ERROR:", _cet_probe["error"])
# 4. RUNNER SELF-ATTESTATION (review item 7.9, farm-runner integrity).
# A compromised runner can bypass every protection implemented in the
# compiler, so the runner states what it used: OS/Python/Cython, the toolchain
# version strings, the hash of the payload it was GIVEN, the hash of the C it
# transformed, the transform seeds, and the hash of every blob it produced.
# The controller verifies this on download (obfuscator.runner_attest.verify)
# against the digest it recorded before upload.
#
# Built with json.dumps over collected values rather than a dict literal: this
# driver is embedded in an f-string, where literal braces are format specifiers
# and a nested dict silently corrupts the template.
def _tool_version(_argv):
    try:
        import subprocess as _sp
        _r = _sp.run(_argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        _lines = (_r.stdout or "").strip().splitlines()
        return _lines[0][:200] if _lines else ""
    except Exception:
        return ""
try:
    import Cython as _Cy
    _cython_v = str(getattr(_Cy, "__version__", ""))
except Exception:
    _cython_v = ""
_artifact_pairs = list()
for _name in sorted(_os.listdir(".")):
    if _name.startswith("payload") and _name.endswith((".so", ".pyd", ".dylib")):
        _artifact_pairs.append((_name, hashlib.sha256(open(_name, "rb").read()).hexdigest()))
_runner_pairs = [
    ("os", _platform.system()),
    ("release", _platform.release()),
    ("machine", _platform.machine()),
    ("python", _hsys.version.split()[0]),
    ("cython", _cython_v),
    ("cc", _tool_version(["cc", "--version"])),
    ("gcc", _tool_version(["gcc", "--version"])),
    ("clang", _tool_version(["clang", "--version"])),
]
_seed_pairs = [
    ("reproducible", _repro_seed.hex()),
    ("diversified", _divers_seed.hex()),
    ("mode", "reproducible" if _os.environ.get("NIXON_REPRODUCIBLE") else "diversified"),
]
# 5. PLATFORM HARDENING VERIFICATION (review §3: verify, don't assume).
# Parse the object we just produced and record what its header ACTUALLY says.
# A toolchain that silently ignored /DYNAMICBASE or -pie shows up as
# applied:false, which is the only honest way to report it.
# No dict literals here: this driver is embedded in an f-string, where literal
# braces are format specifiers. Three separate attempts to add this step failed
# on exactly that, so the values are built with tuples and a helper.
_hardening = None
_hard_verdict = None
try:
    import native_harden as _nh
    _blob = None
    for _n in sorted(_os.listdir(".")):
        if _n.startswith("payload") and _n.endswith((".so", ".pyd", ".dylib")):
            _blob = _n
            break
    if _blob:
        # AUTHENTICODE (§3). Signing is gated on an operator-supplied
        # certificate, read from the environment -- never embedded. With a
        # certificate the PE gains a real WIN_CERTIFICATE and
        # verify_pe_bytes reports authenticode: True; without one the artefact
        # is reported unsigned rather than pretending.
        try:
            import authenticode as _nac
            _creds = _nac.credentials_from_env()
            if _creds:
                _before = open(_blob, "rb").read()
                if _before[:2] == bytes((0x4d, 0x5a)):
                    _after = _nac.sign_pe(
                        _before, _creds["cert"], _creds["key"],
                        _creds.get("password"))
                    with open(_blob, "wb") as _sf:
                        _sf.write(_after)
                    print("authenticode: signed", _blob,
                          "(%d -> %d bytes)" % (len(_before), len(_after)))
                else:
                    print("authenticode: skipped (not a PE)")
            else:
                print("authenticode: no certificate in the environment "
                      "(NIXON_AUTHENTICODE_CERT / _KEY); artefact is unsigned")
        except Exception as _ac_exc:
            print("authenticode: FAILED:", str(_ac_exc)[:200])
            raise
        _raw = open(_blob, "rb").read()
        if _raw[:4] == bytes((0x7f, 0x45, 0x4c, 0x46)):      # ELF
            _rep = _nh.elf_note()
        elif _raw[:2] == bytes((0x4d, 0x5a)):                 # MZ
            _rep = _nh.verify_pe_bytes(_raw)
        elif _raw[:4] in (bytes((0xcf, 0xfa, 0xed, 0xfe)),
                          bytes((0xce, 0xfa, 0xed, 0xfe)),
                          bytes((0xca, 0xfe, 0xba, 0xbe))):   # Mach-O
            _rep = _nh.verify_macho_bytes(_raw)
        else:
            _rep = _nh.unknown_note()
        _hardening = _rep
        # The toolchain matters: GNU ld has no CFG, so demanding it from a
        # mingw build would fail every Windows build forever. check() records
        # that flag as `unavailable` instead, naming the gap rather than
        # hiding it.
        _hard_verdict = _nh.check(_rep, sys.platform, _toolchain)
        # HARD GATE ON THE CFG FUNCTION TABLE (2026-11-21). The verdict was
        # recorded and then ignored, which is how three farm runs shipped a
        # .pyd with CF_INSTRUMENTED and NO function table while every log line
        # said the hardening had been applied. Recording a shortfall is not
        # the same as refusing it: with NIXON_REQUIRE_CFG=1 the build now
        # FAILS with the numbers that explain why.
        #
        # The gate lives in native_harden.cfg_function_table_gate so the same
        # code the runner executes is unit-testable without MSVC; enforcement
        # is scoped to the msvc toolchain inside that function.
        if _os.environ.get("NIXON_REQUIRE_CFG") == "1" and _raw[:2] == bytes((0x4d, 0x5a)):
            _cfg_reason = _nh.cfg_function_table_gate(_rep, _toolchain)
            if _cfg_reason:
                raise SystemExit(_cfg_reason)
            if isinstance(_rep, dict) and _rep.get("cfg_function_table"):
                print("CFG function table present: GuardFlags=%s"
                      % (_rep.get("cfg_guard_flags"),))
except Exception as _hx:
    _hardening = "error: " + str(_hx)[:200]
_top = [
    ("schema", "nx-runner-attestation/v1"),
    ("runner", dict(_runner_pairs)),
    ("toolchain", _toolchain),
    ("payload_sha256", hashlib.sha256(_payload_bytes).hexdigest()),
    ("c_sha256", hashlib.sha256(open("payload.c", "rb").read()).hexdigest()),
    ("seed", dict(_seed_pairs)),
    ("transforms", list(getattr(_res, "transforms_applied", []) or [])),
    ("artifacts", dict(_artifact_pairs)),
    ("hardening", _hardening),
    ("hardening_verdict", _hard_verdict),
    # RUNTIME SMOKE TEST (review register P0-5/P1-7): did the produced blob
    # dlopen and run its module init ON THE OS THAT BUILT IT. One controller
    # download now answers "built AND loads AND executes on its own platform"
    # for all three runners at the same revision.
    ("smoke_test", dict(_smoke)),
    # CET ISOLATION PROBE (review register P1): the same cl.exe/link.exe
    # building a minimal probe with the same hardening flags, parsed back --
    # pins down whether /CETCOMPAT is honored by this toolchain and link
    # style, instead of leaving the farm .pyd's missing CET_COMPAT guessed at.
    ("cet_probe", dict(_cet_probe)),
]
import json as _j
with open("runner-attestation.json", "w", encoding="utf-8") as _af:
    _af.write(_j.dumps(dict(_top), indent=2, sort_keys=True))
print("runner attestation:", dict(_top)["payload_sha256"][:16],
      "blobs:", len(_artifact_pairs))
"""
        # Keep the rendered driver on the instance: create_workflow assembles
        # it as an f-string, and a test needs to compile exactly that text
        # without eval'ing generated source.
        # ASCII-ONLY DRIVER (measured 2026-11-20, farm runners).
        #
        # The driver carries § in its comments ("review §3", "§5"), and the
        # runner writes it to setup_remote.py and imports it. On the runner
        # images Python's source-encoding default is not UTF-8, so importing
        # that file raised
        #
        #   UnicodeEncodeError: 'latin-1' codec can't encode characters in
        #   position 115899-115905: ordinal not in range(256)
        #
        # at IDENTICAL offsets on ubuntu and windows -- which is how it was
        # identified as a fixed property of the generated text rather than
        # anything to do with the payload. (unicode_ids in the payload was
        # ruled out first: the offset did not move when it was disabled.)
        #
        # Fix: the driver must be pure ASCII. Section references become "s3",
        # so no encoding declaration is needed and no runner locale can break
        # the import.
        script_content = script_content.replace("\u00a7", "s")
        self._nx_last_driver = script_content
        # Belt and braces: an explicit coding cookie on line 1, because the
        # uglify above only handles § and a future comment could add another
        # non-ASCII character.
        if any(ord(ch) > 127 for ch in script_content):
            script_content = ("# -*- coding: utf-8 -*-\n"
                              + script_content.lstrip("\n"))
        indented_script = "\n".join(["          " + line for line in script_content.strip().split('\n')])
        # Retained beside the driver for the same reason: a test must be able
        # to assert what the RUNNER will execute (the env block, the matrix,
        # the artifact names) without a token or a network round trip.
        self._nx_last_yaml = None  # assigned after the f-string below
        workflow_yaml = f"""name: Nixon Native Build
on:
  workflow_dispatch:
jobs:
  build-farm:
    runs-on: ${{{{ matrix.os }}}}
    strategy:
      fail-fast: false
      matrix:
        include:
          - os: windows-latest
            suffix: .pyd
            prep_cmd: pip install --require-hashes -r requirements-farm.lock
            build_cmd: python setup_remote.py
          - os: ubuntu-22.04
            suffix: .so
            prep_cmd: pip install --require-hashes -r requirements-farm.lock
            build_cmd: python setup_remote.py
          - os: macos-latest
            # Line audit LA-206: `.dylib` is the Mach-O system-library
            # convention but NOT a Python extension suffix — importlib's
            # EXTENSION_SUFFIXES only knows .cpython-XXX-darwin.so/.abi3.so/
            # .so, so spec_from_file_location returns None for a .dylib and
            # the artifact could never be imported as the extension it is.
            # `.macos.so` ends in a real extension suffix AND carries the
            # platform in its name (the linux artifact is the bare `.so`),
            # so zip names stay unique and platform classification by
            # substring keeps working.
            suffix: .macos.so
            prep_cmd: pip install --require-hashes -r requirements-farm.lock
            build_cmd: python setup_remote.py
    steps:
      - uses: actions/checkout@a37ce9120846195fa4ece8f58b268e6043cb2f26  # pinned immutable; original actions/checkout@v3
      - name: Setup Python
        uses: actions/setup-python@7f4fc3e22c37d6ff65e88745f38bd3157c663f7c  # pinned immutable; original actions/setup-python@v4
        with:
          python-version: '3.11'
      - name: Create Setup Script
        shell: bash
        run: |
          cat <<'EOF' > setup_remote.py
{indented_script}
          EOF
      - name: Install Dependencies
        run: ${{{{ matrix.prep_cmd }}}}
      - name: Compile Native Binary
        # UTF-8 AT PROCESS START (measured 2026-11-20). --transforms +
        # unicode_ids puts non-ASCII identifiers in the payload, and Cython's
        # C emission used a latin-1 stream on the runners:
        #
        #   UnicodeEncodeError: 'latin-1' codec can't encode characters in
        #   position 89052-89060: ordinal not in range(256)
        #
        # Setting os.environ INSIDE the driver was too late: Cython captures
        # its output encoding when the interpreter starts. These must be set
        # on the step, so the child python inherits them before importing
        # anything. PYTHONUTF8=1 makes the whole interpreter assume UTF-8
        # regardless of locale.
        env:
          PYTHONUTF8: "1"
          PYTHONIOENCODING: "utf-8"
          LC_ALL: C.UTF-8
          LANG: C.UTF-8
          # CFG FUNCTION TABLE IS REQUIRED, NOT PREFERRED (2026-11-21). The
          # driver scopes this to the MSVC toolchain internally: mingw/ld has
          # no CFG and keeps its recorded `partial`. On the windows job the
          # linker is link.exe and /GUARD:CF now travels on extra_link_args;
          # a .pyd whose GuardFlags lacks CF_FUNCTION_TABLE_PRESENT fails the
          # job instead of shipping a weaker image under a green check.
          NIXON_REQUIRE_CFG: "1"
        run: ${{{{ matrix.build_cmd }}}}
      - name: List Files (Debug)
        run: ls -R || dir
      - name: Rename Artifact (Standard)
        shell: bash
        run: |
          find . -maxdepth 1 -name "payload*" -type f ! -name "*.py" ! -name "setup_remote.py" ! -name "*.c" -print0 | xargs -0 -I {{}} mv {{}} payload${{{{ matrix.suffix }}}}
      - name: Bind Attestation To Standard Artifact
        shell: bash
        run: |
          python - <<'PY'
          import hashlib, json, os
          std = "payload${{{{ matrix.suffix }}}}"
          src = "runner-attestation.json"
          out = "runner-attestation-" + std + ".json"
          digest = hashlib.sha256(open(std, "rb").read()).hexdigest()
          doc = json.load(open(src, encoding="utf-8"))
          artifacts = dict()
          artifacts[std] = digest
          doc["artifacts"] = artifacts
          fh = open(out, "w", encoding="utf-8")
          json.dump(doc, fh, indent=2, sort_keys=True)
          fh.close()
          os.remove(src)
          PY
      - name: Sign Compiled Artifact
        # Line audit LA-205: the compiled payload itself must carry a
        # signature sidecar into the artifact zip — previously only the
        # farm's source inputs were signed, so download-side verification
        # silently downgraded to unsigned for the binaries that matter.
        # Keys come from operator-configured repository secrets; when no
        # secret is configured the step is a no-op (backward compatible)
        # and download verification continues to warn-audit the downgrade.
        shell: bash
        env:
          NIXON_ED25519_PRIVATE_KEY_HEX: ${{{{ secrets.NIXON_ED25519_PRIVATE_KEY_HEX }}}}
          NIXON_ARTIFACT_KEY_HEX: ${{{{ secrets.NIXON_ARTIFACT_KEY_HEX }}}}
          NIXON_SIGN_KEY: ${{{{ secrets.NIXON_SIGN_KEY }}}}
        run: |
          python - <<'PY'
          import json, os, sys
          std = "payload${{{{ matrix.suffix }}}}"
          sys.path.insert(0, os.getcwd())
          try:
              from scripts.artifact_sign import sign_artifact_auto, default_metadata
          except Exception as exc:
              print("signing unavailable (artifact_sign import failed):", exc)
              sys.exit(0)
          if not os.path.exists(std):
              print("no standard artifact to sign:", std)
              sys.exit(0)
          sig = sign_artifact_auto(std, None, default_metadata(extra={{"file": std}}))
          if sig is None:
              print("no signing key configured - artifact staged unsigned (auditable)")
              sys.exit(0)
          with open(std + ".sig.json", "w", encoding="utf-8") as fh:
              json.dump(sig, fh, sort_keys=True)
          print("signed", std)
          PY
      - name: Upload Artifact
        uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02  # pinned immutable; original actions/upload-artifact@v4        with:
        with:
          name: blob-payload${{{{ matrix.suffix }}}}
          path: |
            payload${{{{ matrix.suffix }}}}
            payload${{{{ matrix.suffix }}}}.sig.json
            runner-attestation-payload${{{{ matrix.suffix }}}}.json
          retention-days: 1
"""
        self._nx_last_yaml = workflow_yaml
        import requests
        url = f"{self.base_url}/repos/{self.username}/{self.repo_name}/contents/.github/workflows/build.yml"  
        with UI.Task("Build Config", "Updating Workflow...") as t:
            for attempt in range(3):
                try:
                    get_r = requests.get(url, headers=self.headers, proxies=self.proxies, verify=True, timeout=30)
                    sha = None
                    if get_r.status_code == 200:
                         sha = get_r.json().get("sha")
                    data = {"message": "Update workflow", "content": base64.b64encode(workflow_yaml.encode()).decode()}
                    if sha: data["sha"] = sha      
                    put_r = requests.put(url, headers=self.headers, json=data, proxies=self.proxies, verify=True, timeout=60)
                    if put_r.status_code in [200, 201]:
                        t.success("Workflow Updated")
                        return
                    else:
                        time.sleep(2)
                except Exception:
                    time.sleep(2)
            t.fail("Workflow Update Failed")
            raise Exception("Failed to update workflow")
    def trigger_and_wait(self, resume_run_id=None):
        # Line audit LA-243: the documented --resume path read the supplied
        # run id and then called this method WITHOUT it, so resume triggerred
        # a brand-new dispatch and waited on whatever run that produced --
        # the exact opposite of resuming.  When resume_run_id is given we
        # skip the dispatch and discovery entirely and wait on the supplied
        # existing run.  Non-numeric ids are rejected up front: GitHub run
        # ids are numeric, and waiting a full deadline cycle on an id that
        # can only 404 is a dishonest failure mode.
        if resume_run_id is not None:
            resume_run_id = str(resume_run_id).strip()
            if not resume_run_id.isdigit():
                print(" [!] --resume run id %r is not a numeric GitHub run id"
                      % (resume_run_id,))
                return None
        print(" [*] [Cloud] Triggering Build Matrix (Win/Lin/Android)...")
        import requests
        # WORKFLOW-PINNED RUN DISCOVERY (measured 2026-11-29).  This used to
        # list ``/actions/runs`` -- the newest run of ANY workflow in the
        # repo.  The farm repo is a reused mutable resource: pushes made while
        # uploading payload/workflow files fire any stale push-triggered
        # workflow still in the repo, and those decoy runs were picked up as
        # "the build".  A decoy that failed fast read as a matrix failure
        # while the real matrix jobs were still queued.  Both the pre-dispatch
        # listing and the poll below are now pinned to build.yml only.
        runs_url = (f"{self.base_url}/repos/{self.username}/{self.repo_name}"
                    "/actions/workflows/build.yml/runs")
        if resume_run_id is not None:
            # resume path: no dispatch, no newest-run discovery -- the run
            # the operator named IS the build.
            run_id = int(resume_run_id)
            print(" [*] Resuming wait on existing run %s (no new dispatch)" % run_id)
            jobs_url = f"{self.base_url}/repos/{self.username}/{self.repo_name}/actions/runs/{run_id}/jobs"
            return self._wait_on_jobs(run_id, jobs_url)
        prev_run_id = None
        try:
            r=requests.get(runs_url,headers=self.headers,proxies=self.proxies,verify=True,timeout=20)
            runs=r.json()
            if runs.get('total_count',0)>0:
                prev_run_id=runs['workflow_runs'][0]['id']
        except Exception: pass
        # Dispatch against the repo's ACTUAL default branch rather than a
        # hardcoded "main": an auto-init'd repo whose default is master (or
        # anything else) otherwise 422s the dispatch -- silently, because the
        # response used to be discarded.
        default_branch = "main"
        try:
            meta = requests.get(f"{self.base_url}/repos/{self.username}/{self.repo_name}",headers=self.headers,proxies=self.proxies,verify=True,timeout=20)
            if getattr(meta, "status_code", None) == 200:
                default_branch = meta.json().get("default_branch") or "main"
        except Exception: pass
        url=f"{self.base_url}/repos/{self.username}/{self.repo_name}/actions/workflows/build.yml/dispatches"
        disp = requests.post(url,headers=self.headers,json={"ref":default_branch},proxies=self.proxies,verify=True, timeout=_GITHUB_REQUEST_TIMEOUT)
        if getattr(disp, "status_code", None) != 204:
            print(f" [!] Workflow dispatch FAILED: HTTP {getattr(disp, 'status_code', '?')}: "
                  f"{getattr(disp, 'text', '')[:200]}")
            return None
        print(" [*] Waiting for runners (this takes 3-5 mins)...")
        run_id=None
        for _ in range(30):
            time.sleep(10)
            r=requests.get(runs_url,headers=self.headers,proxies=self.proxies,verify=True, timeout=_GITHUB_REQUEST_TIMEOUT)
            runs=r.json()
            if runs.get('total_count',0)>0:
                current_id=runs['workflow_runs'][0]['id']
                if current_id != prev_run_id:
                    run_id=current_id
                    break
        if not run_id:
            print(" [!] Timeout waiting for workflow to start.")
            return None
        jobs_url = f"{self.base_url}/repos/{self.username}/{self.repo_name}/actions/runs/{run_id}/jobs"
        return self._wait_on_jobs(run_id, jobs_url)

    def _wait_on_jobs(self, run_id, jobs_url):
        import requests
        job_map = {
            "payload.windows.exe": "Wind",
            "payload.linux.bin": "Linux",
            "payload.macos.bin": "macOS",
            "payload.android.bin": "Android"
        }        
        time.sleep(5)
        job_start_times = {}
        job_end_times = {}
        # An overall deadline: the loop below only breaks when the
        # workflow reports "completed", so a run that never completes (or
        # a farm that stops answering) would poll forever.
        deadline = time.time() + _GITHUB_WAIT_DEADLINE
        while True:
            if time.time() >= deadline:
                print(" [!] Timed out waiting for the build farm. The build "
                      "may still be running on the server.")
                return None
            try:
                r = requests.get(jobs_url, headers=self.headers, proxies=self.proxies, verify=True, timeout=_GITHUB_REQUEST_TIMEOUT)
                jobs_data = r.json()
                jobs = jobs_data.get("jobs", [])
                states = {"Wind": "Q", "Linux": "Q", "macOS": "Q", "Android": "Q"}
                for job in jobs:
                    name = job['name']
                    short_code = None
                    for k, v in job_map.items():
                        if k in name: short_code = v; break
                    if not short_code: continue
                    status = job['status'] 
                    conclusion = job['conclusion']
                    def parse_ts(t):
                        if not t: return 0.0
                        try:
                            t = t.replace('Z', '+00:00')
                            from datetime import datetime
                            return datetime.fromisoformat(t).timestamp()
                        except Exception: return 0.0
                    s_time = parse_ts(job.get('started_at'))
                    c_time = parse_ts(job.get('completed_at'))
                    job_start_times[short_code] = s_time
                    job_end_times[short_code] = c_time
                    if status == "completed":
                        if conclusion == "success": states[short_code] = "✓"
                        elif conclusion == "skipped": states[short_code] = "-"
                        # FAILURE MAPPING (measured 2026-11-29): a completed
                        # job whose conclusion is failure/cancelled/timed_out
                        # used to fall through and render as "Q" forever --
                        # the UI then showed four perpetually-queued jobs for
                        # a run whose matrix had in fact failed within its
                        # first minute.
                        else: states[short_code] = "✗"
                    elif status == "in_progress":
                        states[short_code] = "IP"
                    else:
                        states[short_code] = "Q"
                r_wf = requests.get(f"{self.base_url}/repos/{self.username}/{self.repo_name}/actions/runs/{run_id}", headers=self.headers, proxies=self.proxies, verify=True, timeout=_GITHUB_REQUEST_TIMEOUT)
                wf_data = r_wf.json()
                wf_status = wf_data.get('status')
                wf_conclusion = wf_data.get('conclusion')
                for _ in range(100):
                    ui_parts = []
                    now = time.time()                    
                    for p in ["Wind", "Linux", "macOS", "Android"]: 
                        s = states.get(p, "Q")
                        start = job_start_times.get(p, 0.0)
                        end = job_end_times.get(p, 0.0)
                        duration = 0.0
                        if s == "IP":
                             if start > 0: duration = now - start
                        elif s in ["✓", "✗", "-"]:
                             if end > start: duration = end - start
                        color = UI.RESET
                        if s == "IP": color = UI.YELLOW
                        elif s == "✓": color = UI.GREEN
                        elif s == "✗": color = UI.RED
                        ui_parts.append(f"[{p}:{color}{s}{UI.RESET} {duration:.2f}s]")
                    status_line = " ".join(ui_parts)
                    sys.stdout.write(f"\r\033[K    ↳ Status: {status_line}")
                    sys.stdout.flush()
                    if wf_status == "completed": break
                    time.sleep(0.1)
                if wf_status == "completed":
                    print("")
                    if wf_conclusion == "success":
                        print(" [+] Build SUCCESS!")
                        return run_id
                    else:
                        print(" [!] Build FAILED on GitHub side.")
                        # FAILURE EVIDENCE (measured 2026-11-29): the farm
                        # repo is deleted right after a failed build, taking
                        # the run logs with it, so the only diagnostics that
                        # survive are what is printed HERE.  Re-fetch the job
                        # list one final time -- the states rendered in the
                        # UI lag completion by a poll iteration -- and dump
                        # every job's status/conclusion plus the failing
                        # step names.
                        try:
                            fin = requests.get(jobs_url, headers=self.headers, proxies=self.proxies, verify=True, timeout=_GITHUB_REQUEST_TIMEOUT)
                            for job in fin.json().get("jobs", []):
                                print(f"    [job] {job.get('name')}: status={job.get('status')} "
                                      f"conclusion={job.get('conclusion')}")
                                for step in job.get("steps", []) or []:
                                    if step.get("conclusion") not in (None, "success", "skipped"):
                                        print(f"          step '{step.get('name')}': {step.get('conclusion')}")
                        except Exception:
                            pass
                        return None
            except KeyboardInterrupt:
                raise
            except Exception:
                time.sleep(5)

    def download_artifacts(self,run_id,output_dir,sign_key_hex=None):
        print(f" [*] [Cloud] Downloading binaries to {output_dir}...")
        import requests
        os.makedirs(output_dir,exist_ok=True)
        # Integrity model (documented): artifacts come over authenticated
        # TLS (verify=True) from the repo's own Actions runs — the channel
        # is the integrity mechanism (GitHub's API provides no artifact
        # content hash to pin against). Below adds timeouts, HTTP-status
        # enforcement, and ZipSlip confinement on top of that channel.
        # ADR-0005 adds: verify-before-extract against any *.sig.json
        # sidecars inside the zips when a key is configured (explicit hex
        # or NIXON_ARTIFACT_KEY_HEX / NIXON_SIGN_KEY); mismatch raises
        # fail-closed before extract. No key → auditable warning + proceed.
        _sign_key = _artifact_sign_key(sign_key_hex)
        # Rate-limit resilience (ported from the removed Nuitka farm): a 429
        # on the artifact listing is waited out with the server's own
        # Retry-After and retried once, not treated as terminal.
        r=requests.get(f"{self.base_url}/repos/{self.username}/{self.repo_name}/actions/runs/{run_id}/artifacts",headers=self.headers,proxies=self.proxies,verify=True,timeout=30)
        if getattr(r, 'status_code', None) == 429:
            time.sleep(_github_retry_after(r))
            r=requests.get(f"{self.base_url}/repos/{self.username}/{self.repo_name}/actions/runs/{run_id}/artifacts",headers=self.headers,proxies=self.proxies,verify=True,timeout=30)
        r.raise_for_status()
        artifacts=r.json().get('artifacts',[])
        for art in artifacts:
            name=art['name']
            down_url=art['archive_download_url']
            zip_resp=requests.get(down_url,headers=self.headers,stream=True,proxies=self.proxies,verify=True,timeout=120)
            zip_resp.raise_for_status()
            zip_path=os.path.join(output_dir,f"{name}.zip")
            with open(zip_path,"wb")as f:f.write(zip_resp.content)
            if not _verify_download_zip(zip_path, name, _sign_key):
                raise ValueError(
                    "artifact verification refused for %r" % (name,))
            clean_name=name.replace("blob-","")
            if "android.so" in clean_name: clean_name = "android.so"
            final_path=os.path.join(output_dir,clean_name)
            attestation_path=os.path.join(
                output_dir,"runner-attestation-%s.json" % clean_name)
            # Extract each matrix artifact in isolation. Every job uploads a
            # file literally named runner-attestation.json; extracting all
            # zips directly into output_dir used to overwrite all but one
            # attestation, so the controller verified whichever platform
            # happened to be extracted last and rejected the renamed blobs
            # from the others.
            with tempfile.TemporaryDirectory(
                    prefix=".%s-" % name, dir=output_dir) as _extract_dir:
                _extract_zip_confined(zip_path, _extract_dir)
                for root,dirs,files in os.walk(_extract_dir):
                    for f in files:
                        src=os.path.join(root,f)
                        if f in ("runner-attestation.json",
                                 "runner-attestation-%s.json" % clean_name):
                            shutil.move(src, attestation_path)
                        elif src != final_path and (
                                f == clean_name or
                                (f.endswith(clean_name)
                                 and not f.endswith(".json"))):
                            # endswith rather than substring: ``payload.so``
                            # is a substring of ``payload.so.sig.json``, so
                            # the old containment test moved the SIGNATURE
                            # over the artifact itself.
                            shutil.move(src, final_path)
            os.remove(zip_path)
            print(f"    [+] Acquired: {clean_name}")
    def nuke(self):
        import requests
        url = f"{self.base_url}/repos/{self.username}/{self.repo_name}"
        requests.delete(url, headers=self.headers, proxies=self.proxies, verify=True, timeout=_GITHUB_REQUEST_TIMEOUT)
        UI.dot_item("Cleanup", "Repository Nuked", "SCORCHED")
def _upx_tools_dir():
    """Where downloaded UPX archives land.

    Extracted so tests can confine the download tree to tmp_path instead
    of writing into the source checkout (LA-1337).
    """
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), ".tools")


def ensure_upx_installed():
    import shutil
    import urllib.request
    if shutil.which("upx"):
        return shutil.which("upx")
    print("    [*] UPX not found, attempting install...")
    try:
        if sys.platform.startswith("linux"):
            for cmd in [
                ["sudo", "apt-get", "install", "-y", "upx-ucl"],
                ["sudo", "dnf", "install", "-y", "upx"],
                ["sudo", "pacman", "-S", "--noconfirm", "upx"],
            ]:
                try:
                    subprocess.run(cmd, check=True, capture_output=True, timeout=60, stdin=subprocess.DEVNULL)
                    if shutil.which("upx"): return shutil.which("upx")
                except Exception: pass
        elif sys.platform == "darwin":
            try:
                subprocess.run(["brew", "install", "upx"], check=True, capture_output=True, timeout=120)
                if shutil.which("upx"): return shutil.which("upx")
            except Exception: pass
        elif sys.platform == "win32":
            try:
                subprocess.run(["choco", "install", "upx", "-y"], check=True, capture_output=True, timeout=120)
                if shutil.which("upx"): return True
            except Exception: pass
            try:
                subprocess.run(["winget", "install", "upx"], check=True, capture_output=True, timeout=120)
                if shutil.which("upx"): return True
            except Exception: pass
    except Exception as e:
        print(f"    [!] Package manager install failed: {e}")
    try:
        print("    [*] Attempting direct UPX binary download...")
        upx_version = "4.2.2"
        upx_urls = {
            "linux": f"https://github.com/upx/upx/releases/download/v{upx_version}/upx-{upx_version}-amd64_linux.tar.xz",
            "darwin": f"https://github.com/upx/upx/releases/download/v{upx_version}/upx-{upx_version}-amd64_macos.tar.xz",
            "win32": f"https://github.com/upx/upx/releases/download/v{upx_version}/upx-{upx_version}-win64.zip",
        }
        plat_key = "linux" if sys.platform.startswith("linux") else sys.platform
        if plat_key not in upx_urls:
            print(f"    [!] No UPX binary available for platform: {sys.platform}")
            return False
        url = upx_urls[plat_key]
        local_tools_dir = _upx_tools_dir()
        os.makedirs(local_tools_dir, exist_ok=True)
        archive_path = os.path.join(local_tools_dir, os.path.basename(url))
        urllib.request.urlretrieve(url, archive_path)
        # The archive is about to become executable code on this machine (the
        # binary is chmod'd and prepended to PATH below). Nothing verified it:
        # a compromised release or CDN mirror meant code execution on the
        # builder. When NIXON_UPX_SHA256 is set the hash is enforced; when it
        # is not, the hash is printed so it can be pinned. The pin pattern is
        # the same one the JIT loader hooks use (RUNTIME_JIT_SO_SHA256).
        import hashlib as _hl
        with open(archive_path, "rb") as _af:
            _got = _hl.sha256(_af.read()).hexdigest()
        _want = os.environ.get("NIXON_UPX_SHA256", "").strip().lower()
        if _want and _got != _want:
            print(f"    [!] UPX archive sha256 {_got} != pinned {_want}; refusing it")
            try:
                os.remove(archive_path)
            except OSError:
                pass
            return False
        if not _want:
            # Download-and-exec without a pinned hash is exactly the
            # supply chain the pin exists to stop (audit round 2).
            print(f"    [!] UPX archive sha256 {_got} but no pin set; "
                  "refusing download (set NIXON_UPX_SHA256)")
            try:
                os.remove(archive_path)
            except OSError:
                pass
            return False
        if archive_path.endswith(".zip"):
            _extract_zip_confined(archive_path, local_tools_dir)
        elif archive_path.endswith(".tar.xz"):
            _extract_tar_confined(archive_path, local_tools_dir, "r:xz")
        for root, dirs, files in os.walk(local_tools_dir):
            for f in files:
                if f in ("upx", "upx.exe"):
                    upx_path = os.path.join(root, f)
                    if sys.platform != "win32":
                        os.chmod(upx_path, 0o755)
                    os.environ["PATH"] = root + os.pathsep + os.environ.get("PATH", "")
                    print(f"    [+] UPX downloaded and available at: {upx_path}")
                    return True
        print("    [!] UPX binary not found in download")
        return False
    except Exception as e:
        print(f"    [!] UPX download failed: {e}")
        return False
def strip_binary(path):
    import shutil
    if not os.path.isfile(path):
        return False
    fname = os.path.basename(path).lower()
    host_os = sys.platform
    target_os = None
    # Policy (explicit): Android/ARM artifacts are NEVER stripped —
    # host binutils would corrupt cross-arch binaries. This early
    # return also makes any "android" alternative below unreachable
    # by design (kept out deliberately, not a dead branch).
    if "android" in fname or "arm" in fname:
        print(f"    [!] Skipping strip for {fname} (Cross-arch safety)")
        return False
    if "linux" in fname:
        target_os = "linux"
    elif "macos" in fname or "darwin" in fname:
        target_os = "darwin"
    elif "windows" in fname or fname.endswith(".exe") or fname.endswith(".pyd"):
        target_os = "windows"
    else:
        if fname.endswith(".so"):
            target_os = "linux"
        elif fname.endswith(".dylib"):
            target_os = "darwin"
        elif fname.endswith(".dll") or fname.endswith(".exe"):
            target_os = "windows"
    if target_os is None:
        print(f"    [!] Cannot determine target OS for {fname}, skipping strip")
        return False
    can_strip = False
    strip_cmd = None
    if shutil.which("llvm-strip"):
        strip_cmd = ["llvm-strip", "--strip-all", path]
        can_strip = True
    elif shutil.which("strip"):
        if host_os.startswith("linux") and target_os == "linux":
            strip_cmd = ["strip", "--strip-all", path]
            can_strip = True
        elif host_os == "darwin" and target_os == "darwin":
            strip_cmd = ["strip", "-x", path]
            can_strip = True
        elif host_os == "win32" and target_os == "windows":
            strip_cmd = ["strip", "--strip-all", path]
            can_strip = True
        else:
            print(f"    [!] Cannot strip {target_os} binary on {host_os} host (install llvm-strip for cross-platform support)")
            return False
    else:
        print("    [!] No strip tool available")
        return False
    if not can_strip or not strip_cmd:
        return False
    try:
        subprocess.run(strip_cmd, check=True, capture_output=True, timeout=60)
        print(f"    [+] Stripped: {os.path.basename(path)}")
        return True
    except subprocess.TimeoutExpired:
        print(f"    [!] Strip timed out for {os.path.basename(path)}")
        return False
    except Exception as e:
        print(f"    [!] Strip failed for {os.path.basename(path)}: {e}")
        return False
def compress_with_upx(path, level=9):
    if not os.path.isfile(path):
        return False
    try:
        orig_size = os.path.getsize(path)
        cmd = ["upx", f"-{level}", "--best", "--lzma", "-q", path]
        result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if result.returncode == 0:
            new_size = os.path.getsize(path)
            ratio = (1 - new_size / orig_size) * 100 if orig_size > 0 else 0
            print(f"    [+] UPX: {os.path.basename(path)} ({orig_size//1024}KB -> {new_size//1024}KB, -{ratio:.1f}%)")
            return True
        else:
            print(f"    [!] UPX skip: {os.path.basename(path)} (may be unsupported)")
            return False
    except Exception as e:
        print(f"    [!] UPX error for {os.path.basename(path)}: {e}")
        return False
def optimize_and_pack_binaries(dist_dir):
    import tarfile
    binary_files = {}
    for fname in os.listdir(dist_dir):
        fpath = os.path.join(dist_dir, fname)
        if not os.path.isfile(fpath) or fname.endswith(".zip") or fname.endswith(".tar"):
            continue
        fname_lower = fname.lower()
        # Farm artifacts are normally standardised as payload.pyd/.so/.dylib,
        # not names containing the platform. Accept both naming schemes;
        # otherwise the exact files this pipeline downloads are silently
        # ignored and no tar is produced.
        if "windows" in fname_lower or fname_lower.endswith((".pyd", ".exe")):
            binary_files["windows"] = fpath
        elif "android" in fname_lower:
            binary_files["android"] = fpath
        elif "macos" in fname_lower or "darwin" in fname_lower or fname_lower.endswith(".dylib"):
            binary_files["darwin"] = fpath
        elif ("linux" in fname_lower and "android" not in fname_lower) or fname_lower.endswith(".so"):
            binary_files["linux"] = fpath
    if not binary_files:
        print("    [!] No binaries found to optimize")
        return None
    print(f"    [*] Found {len(binary_files)} binaries to optimize...")
    for _plat, fpath in binary_files.items():
        strip_binary(fpath)
    if ensure_upx_installed():
        for _plat, fpath in binary_files.items():
            compress_with_upx(fpath)
    else:
        print("    [!] Skipping UPX compression (not available)")
    tar_path = os.path.join(dist_dir, "binaries.tar")
    with tarfile.open(tar_path, "w", encoding='utf-8') as tar:
        for platform, fpath in binary_files.items():
            arcname = f"payload.{platform}" + (".exe" if platform == "windows" else ".bin")
            tar.add(fpath, arcname=arcname)
            print(f"    [+] Packed: {arcname}")
    print(f"    [+] Created TAR archive: {tar_path} ({os.path.getsize(tar_path)//1024}KB)")
    return tar_path
def generate_tar_loader_script(tar_path):
    import tarfile as tf
    import io as _io
    with open(tar_path, "rb") as f:
        tar_data = f.read()
    bio = _io.BytesIO()
    with tf.open(fileobj=_io.BytesIO(tar_data), mode="r") as src_tar:
        with tf.open(fileobj=bio, mode="w:xz", preset=9, encoding='utf-8') as dst_tar:
            for member in src_tar.getmembers():
                dst_tar.addfile(member, src_tar.extractfile(member))
    xz_payload = bio.getvalue()
    loader_stub = r'''# -*- coding: utf-8 -*-
import sys,os,tarfile,io,subprocess,platform,tempfile,shutil,stat,base64
def run_payload():
    s = platform.system().lower()
    is_android = "android" in s or os.path.exists("/data/data/com.termux") or os.path.exists("/system/build.prop")
    target = ""
    if "windows" in s: target = "windows"
    elif "darwin" in s: target = "darwin"
    elif is_android: target = "android"
    elif "linux" in s: target = "linux"
    else: return
    try:
        me = sys.argv[0]
        if not os.path.exists(me): me = __file__
        with open(me, "rb") as f:
            content = f.read()
        sep = b"\n#_NX_PAYLOAD_START_#\n"
        idx = content.find(sep)
        if idx == -1: return
        archive_data = content[idx + len(sep):]
        # generate_xz_loader_file stores the binary archive as base64 inside a
        # Python comment. Raw appended xz bytes are not valid Python source, so
        # the loader file could not even be imported before this encoding existed.
        if archive_data.startswith(b"#"):
            archive_data = base64.b64decode(
                archive_data.strip().replace(b"\n#", b"").replace(b"#", b"", 1))
        with tarfile.open(fileobj=io.BytesIO(archive_data), mode="r:xz") as tar:
            ext = ".exe" if target == "windows" else ".bin"
            member_name = "payload." + target + ext
            try:
                member = tar.getmember(member_name)
            except KeyError:
                if target == "android":
                    try: member = tar.getmember("payload.linux.bin")
                    except Exception: return
                else: return
            mem_path = "/dev/shm" if os.path.exists("/dev/shm") else tempfile.gettempdir()
            fd, tmp_path = tempfile.mkstemp(suffix=ext, dir=mem_path)
            with os.fdopen(fd, "wb") as f_out:
                shutil.copyfileobj(tar.extractfile(member), f_out)
            if target != "windows":
                try:
                    st = os.stat(tmp_path)
                    os.chmod(tmp_path, st.st_mode | stat.S_IEXEC)
                except Exception: pass
            try:
                # Same as the universal loader: propagate the payload's status and
                # bound its runtime instead of swallowing both.
                _rc = subprocess.call([tmp_path] + sys.argv[1:], timeout=3600)
            finally:
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
            sys.exit(_rc)
    except SystemExit:
        raise
    except Exception as _e:
        sys.stderr.write("[loader] failed: %s\n" % (_e,))
        sys.exit(1)
if __name__=="__main__":
    run_payload()
'''
    return loader_stub, xz_payload
def generate_xz_loader_file(tar_path, output_path):
    loader_stub, xz_payload = generate_tar_loader_script(tar_path)
    # The output must itself be valid Python. Appending raw xz bytes made the
    # loader fail at parse time with "source code cannot contain null bytes";
    # a base64 comment keeps the payload inert to the Python parser and the
    # runtime decodes it after the marker.
    encoded = base64.b64encode(xz_payload)
    commented = b"\n".join(
        b"#" + encoded[i:i + 76] for i in range(0, len(encoded), 76))
    final_content = (loader_stub.encode('utf-8') +
                     b"\n#_NX_PAYLOAD_START_#\n" + commented + b"\n")
    with open(output_path, "wb") as f:
        f.write(final_content)
    return output_path
