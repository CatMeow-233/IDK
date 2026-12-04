from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import textwrap
from dataclasses import dataclass, field
from pathlib import Path

from leanc.rules.c_names import RESERVED_IDENTIFIER_RE
from leanc.toolchain.tools import find_clang

REPO = Path(__file__).resolve().parent.parent
MODULE_PATH = REPO / "leanc" / "rules" / "glibc_names.py"
DESCRIPTION = "check (and --fix) the pinned glibc name list in leanc/rules/glibc_names.py against this host's glibc headers"
EXIT_OK = 0
EXIT_STALE = 1
EXIT_SCAN_FAILED = 2
DECLARATION_KINDS = frozenset({"FunctionDecl", "VarDecl"})
SCAN_FLAGS = ("-std=gnu17", "-D_GNU_SOURCE", "-x", "c", "-w", "-fsyntax-only", "-Xclang", "-ast-dump=json", "-")
VERSION_FLAGS = ("-std=gnu17", "-D_GNU_SOURCE", "-x", "c", "-E", "-P", "-")
VERSION_MARKER = "LEANC_GLIBC_VERSION"
VERSION_PROBE = f"#include <features.h>\n{VERSION_MARKER} __GLIBC__ . __GLIBC_MINOR__\n"
VERSION_RE = re.compile(rf"^{VERSION_MARKER} (\d+) \. (\d+)$", re.MULTILINE)
SCAN_TIMEOUT_S = 120
SCAN_DESCRIPTION = (
    "python -m scripts.glibc_names: clang -std=gnu17 -D_GNU_SOURCE -x c -w -fsyntax-only -Xclang -ast-dump=json on "
    "each pinned libc6-dev header alone; every top-level non-implicit FunctionDecl or VarDecl name of the translation "
    "unit (kernel headers those headers include count too), minus the reserved identifiers forbidden_definition "
    "already rejects"
)
DESCRIPTION_CHUNK = 100
NAMES_PER_LINE_WIDTH = 116
NAME_LINE_START = "       "
REPORTED_DIFFERENCES = 20
NAMES_ASSIGNMENT = "GLIBC_NAMES: frozenset[str] = frozenset(\n"
PINNED_NAME_RE = re.compile(r'"([A-Za-z_][A-Za-z0-9_]*)",')
HEADERS_NOT_SELF_CONTAINED = ("regexp.h", "sys/elf.h", "sys/vm86.h")
HEADERS = (
        "aio.h", "aliases.h", "alloca.h", "ar.h", "argp.h", "argz.h", "arpa/ftp.h", "arpa/inet.h", "arpa/nameser.h",
        "arpa/nameser_compat.h", "arpa/telnet.h", "arpa/tftp.h", "assert.h", "byteswap.h", "complex.h", "cpio.h",
        "ctype.h", "dirent.h", "dlfcn.h", "elf.h", "endian.h", "envz.h", "err.h", "errno.h", "error.h",
        "execinfo.h", "fcntl.h", "features.h", "fenv.h", "fmtmsg.h", "fnmatch.h", "fpu_control.h", "fstab.h",
        "fts.h", "ftw.h", "gconv.h", "getopt.h", "glob.h", "grp.h", "gshadow.h", "iconv.h", "ieee754.h",
        "ifaddrs.h", "inttypes.h", "langinfo.h", "lastlog.h", "libgen.h", "libintl.h", "limits.h", "link.h",
        "locale.h", "malloc.h", "math.h", "mcheck.h", "memory.h", "mntent.h", "monetary.h", "mqueue.h",
        "net/ethernet.h", "net/if.h", "net/if_arp.h", "net/if_packet.h", "net/if_ppp.h", "net/if_shaper.h",
        "net/if_slip.h", "net/ppp_defs.h", "net/route.h", "netash/ash.h", "netatalk/at.h", "netax25/ax25.h",
        "netdb.h", "neteconet/ec.h", "netinet/ether.h", "netinet/icmp6.h", "netinet/if_ether.h",
        "netinet/if_fddi.h", "netinet/if_tr.h", "netinet/igmp.h", "netinet/in.h", "netinet/in_systm.h",
        "netinet/ip.h", "netinet/ip6.h", "netinet/ip_icmp.h", "netinet/tcp.h", "netinet/udp.h", "netipx/ipx.h",
        "netiucv/iucv.h", "netpacket/packet.h", "netrom/netrom.h", "netrose/rose.h", "nfs/nfs.h", "nl_types.h",
        "nss.h", "obstack.h", "paths.h", "poll.h", "printf.h", "proc_service.h", "protocols/routed.h",
        "protocols/rwhod.h", "protocols/talkd.h", "protocols/timed.h", "pthread.h", "pty.h", "pwd.h", "re_comp.h",
        "regex.h", "resolv.h", "rpc/netdb.h", "sched.h", "scsi/scsi.h", "scsi/scsi_ioctl.h", "scsi/sg.h",
        "search.h", "semaphore.h", "setjmp.h", "sgtty.h", "shadow.h", "signal.h", "spawn.h", "stab.h", "stdbit.h",
        "stdint.h", "stdio.h", "stdio_ext.h", "stdlib.h", "string.h", "strings.h", "sys/acct.h", "sys/auxv.h",
        "sys/bitypes.h", "sys/cdefs.h", "sys/debugreg.h", "sys/dir.h", "sys/epoll.h", "sys/errno.h",
        "sys/eventfd.h", "sys/fanotify.h", "sys/fcntl.h", "sys/file.h", "sys/fsuid.h", "sys/gmon.h",
        "sys/gmon_out.h", "sys/inotify.h", "sys/io.h", "sys/ioctl.h", "sys/ipc.h", "sys/kd.h", "sys/klog.h",
        "sys/mman.h", "sys/mount.h", "sys/msg.h", "sys/mtio.h", "sys/param.h", "sys/pci.h", "sys/perm.h",
        "sys/personality.h", "sys/pidfd.h", "sys/poll.h", "sys/prctl.h", "sys/procfs.h", "sys/profil.h",
        "sys/ptrace.h", "sys/queue.h", "sys/quota.h", "sys/random.h", "sys/raw.h", "sys/reboot.h", "sys/reg.h",
        "sys/resource.h", "sys/rseq.h", "sys/select.h", "sys/sem.h", "sys/sendfile.h", "sys/shm.h", "sys/signal.h",
        "sys/signalfd.h", "sys/single_threaded.h", "sys/socket.h", "sys/socketvar.h", "sys/soundcard.h",
        "sys/stat.h", "sys/statfs.h", "sys/statvfs.h", "sys/swap.h", "sys/syscall.h", "sys/sysinfo.h",
        "sys/syslog.h", "sys/sysmacros.h", "sys/termios.h", "sys/time.h", "sys/timeb.h", "sys/timerfd.h",
        "sys/times.h", "sys/timex.h", "sys/ttychars.h", "sys/ttydefaults.h", "sys/types.h", "sys/ucontext.h",
        "sys/uio.h", "sys/un.h", "sys/unistd.h", "sys/user.h", "sys/utsname.h", "sys/vfs.h", "sys/vlimit.h",
        "sys/vt.h", "sys/wait.h", "sys/xattr.h", "syscall.h", "sysexits.h", "syslog.h", "tar.h", "termio.h",
        "termios.h", "tgmath.h", "thread_db.h", "threads.h", "time.h", "ttyent.h", "uchar.h", "ucontext.h",
        "ulimit.h", "unistd.h", "utime.h", "utmp.h", "utmpx.h", "values.h", "wait.h", "wchar.h", "wctype.h",
        "wordexp.h",
)


@dataclass(frozen=True)
class Regeneration:
    version: str | None
    names: frozenset[str]
    problems: tuple[str, ...] = ()


@dataclass
class _Scan:
    names: set[str] = field(default_factory=set)
    problems: list[str] = field(default_factory=list)


def declared_names(dump: bytes) -> frozenset[str]:
    tree = json.loads(dump)
    return frozenset(
        node["name"]
        for node in tree.get("inner", [])
        if node.get("kind") in DECLARATION_KINDS and node.get("name") and not node.get("isImplicit")
    )


def pinned_names(names: frozenset[str] | set[str]) -> frozenset[str]:
    return frozenset(name for name in names if not RESERVED_IDENTIFIER_RE.match(name))


def _compile(clang: str, flags: tuple[str, ...], text: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([clang, *flags], input=text.encode("utf-8"), capture_output=True, timeout=SCAN_TIMEOUT_S, check=False)


def _include(header: str) -> str:
    return f"#include <{header}>\n"


def _missing(header: str, stderr: bytes) -> bool:
    return f"'{header}' file not found".encode() in stderr


def _first_error(stderr: bytes) -> str:
    lines = stderr.decode("utf-8", "replace").splitlines()
    return next((line for line in lines if "error" in line), lines[0] if lines else "no diagnostic")


def glibc_version(clang: str) -> tuple[str | None, str | None]:
    proc = _compile(clang, VERSION_FLAGS, VERSION_PROBE)
    match = VERSION_RE.search(proc.stdout.decode("utf-8", "replace"))
    if proc.returncode != 0 or match is None:
        return None, f"cannot read __GLIBC__ / __GLIBC_MINOR__ from <features.h>: {_first_error(proc.stderr)}"
    return f"{match.group(1)}.{match.group(2)}", None


def _scan_header(clang: str, header: str, scan: _Scan) -> None:
    proc = _compile(clang, SCAN_FLAGS, _include(header))
    if _missing(header, proc.stderr):
        scan.problems.append(f"<{header}> is missing: install the libc6-dev headers the pin was made from")
    elif proc.returncode != 0:
        scan.problems.append(f"<{header}> no longer compiles alone: {_first_error(proc.stderr)}")
    else:
        scan.names |= declared_names(proc.stdout)


def _check_not_self_contained(clang: str, header: str, scan: _Scan) -> None:
    proc = _compile(clang, SCAN_FLAGS, _include(header))
    if _missing(header, proc.stderr):
        scan.problems.append(f"<{header}> is missing: install the libc6-dev headers the pin was made from")
    elif proc.returncode == 0:
        scan.problems.append(f"<{header}> now compiles alone: move it from HEADERS_NOT_SELF_CONTAINED to HEADERS")


def regenerate(
    clang: str, headers: tuple[str, ...] = HEADERS, not_self_contained: tuple[str, ...] = HEADERS_NOT_SELF_CONTAINED
) -> Regeneration:
    scan = _Scan()
    version, problem = glibc_version(clang)
    if problem:
        scan.problems.append(problem)
    for header in headers:
        _scan_header(clang, header, scan)
    for header in not_self_contained:
        _check_not_self_contained(clang, header, scan)
    return Regeneration(version, pinned_names(scan.names), tuple(scan.problems))


def _name_lines(names: frozenset[str]) -> list[str]:
    lines: list[str] = []
    line = NAME_LINE_START
    for name in sorted(names):
        item = f' "{name}",'
        if len(line) + len(item) > NAMES_PER_LINE_WIDTH:
            lines.append(line)
            line = NAME_LINE_START
        line += item
    lines.append(line)
    return lines


def _description_lines() -> str:
    chunks = textwrap.wrap(SCAN_DESCRIPTION, DESCRIPTION_CHUNK, drop_whitespace=False, break_on_hyphens=False)
    return "\n".join(f"    {json.dumps(chunk)}" for chunk in chunks)


def render(version: str, names: frozenset[str], header_count: int = len(HEADERS)) -> str:
    body = "\n".join(_name_lines(names))
    return (
        "from __future__ import annotations\n\n"
        '__all__ = ["GLIBC_NAMES", "GLIBC_NAMES_SCAN", "GLIBC_NAMES_SCANNED_HEADERS", "GLIBC_NAMES_VERSION"]\n\n'
        f'GLIBC_NAMES_VERSION = "{version}"\n'
        f"GLIBC_NAMES_SCANNED_HEADERS = {header_count}\n"
        f"GLIBC_NAMES_SCAN = (\n{_description_lines()}\n)\n\n"
        f"{NAMES_ASSIGNMENT}    {{\n"
        f"{body}\n"
        "    }\n)\n"
    )


def _pinned_text() -> str:
    return MODULE_PATH.read_text(encoding="utf-8") if MODULE_PATH.is_file() else ""


def _differences(current: str, regeneration: Regeneration) -> list[str]:
    _, _, listed = current.partition(NAMES_ASSIGNMENT)
    pinned = frozenset(PINNED_NAME_RE.findall(listed))
    version = re.search(r'^GLIBC_NAMES_VERSION = "([^"]*)"$', current, re.MULTILINE)
    out = [f"pinned glibc {version.group(1) if version else '?'}, host glibc {regeneration.version}"]
    added = sorted(regeneration.names - pinned)
    removed = sorted(pinned - regeneration.names)
    out.append(f"{len(added)} name(s) only on the host: {' '.join(added[:REPORTED_DIFFERENCES])}")
    out.append(f"{len(removed)} name(s) only in the pin: {' '.join(removed[:REPORTED_DIFFERENCES])}")
    if not added and not removed:
        out.append("the names agree; the module text differs from what the generator renders (format or provenance)")
    return out


def check(clang: str | None) -> tuple[int, list[str]]:
    if clang is None:
        return EXIT_SCAN_FAILED, ["clang not found: the glibc name pin is regenerated with clang"]
    regeneration = regenerate(clang)
    if regeneration.problems or regeneration.version is None:
        return EXIT_SCAN_FAILED, list(regeneration.problems)
    current = _pinned_text()
    if current == render(regeneration.version, regeneration.names):
        return EXIT_OK, [f"glibc {regeneration.version}: {len(regeneration.names)} names, pin up to date"]
    return EXIT_STALE, [
        (f"{MODULE_PATH.relative_to(REPO)} does not match this host's glibc headers; run python -m scripts.glibc_names "
         "--fix only when the new glibc is the one Lean C should pin"),
        *_differences(current, regeneration),
    ]


def fix(clang: str | None) -> tuple[int, list[str]]:
    if clang is None:
        return EXIT_SCAN_FAILED, ["clang not found: the glibc name pin is regenerated with clang"]
    regeneration = regenerate(clang)
    if regeneration.problems or regeneration.version is None:
        return EXIT_SCAN_FAILED, list(regeneration.problems)
    MODULE_PATH.write_text(render(regeneration.version, regeneration.names), encoding="utf-8")
    return EXIT_OK, [f"wrote {MODULE_PATH.relative_to(REPO)}: glibc {regeneration.version}, {len(regeneration.names)} names"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m scripts.glibc_names", description=DESCRIPTION)
    parser.add_argument("--fix", action="store_true", help="rewrite leanc/rules/glibc_names.py from this host")
    args = parser.parse_args(argv)
    code, lines = (fix if args.fix else check)(find_clang())
    for line in lines:
        print(line, file=sys.stdout if code == EXIT_OK else sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
