"""The kernel's bounds on a parsing child (T007 slice 2, ADR-055 point 4): what an audit hook (child._audit) cannot
promise, since code that does not go through Python raises no audit event (PEP 578: audit hooks are no sandbox).

Two steps, each raising Unconfined for any bound it cannot set (the child then parses nothing):
- `tie`, before the child reads anything: it dies with the process that started it (PR_SET_PDEATHSIG, SIGKILL), which
  must still be that process, and it cannot be dumped (PR_SET_DUMPABLE 0: no core file of its memory, which holds the
  original, and no process of its user's may ptrace it);
- `seal`, once it has read its input and loaded all it runs, before it parses: no_new_privs, then seccomp: of the
  system calls only those it needs to compute and write its answer to the files it has open (ALLOWED): no file opened,
  looked up or listed by its name (neither its contents nor whether it is there, its size or its times: open, stat,
  access, readlink…, of any file), no fcntl or ioctl, no socket, no process or thread started, no program run,
  nothing that reaches another process (ptrace, process_vm, pidfd, perf) or gets around the filter (io_uring), no
  prctl (what `tie` set stays); a signal or a resource limit only for itself (OWN), a clock only of the fixed ones
  (CLOCKS: a process's CPU clock is named by its id). Any other call fails with EPERM; a call in another ABI kills it.
On x86_64 (the system call numbers are x86_64's; on any other machine `seal` raises Unconfined), Linux 4.14 or later
(SECCOMP_RET_KILL_PROCESS; sandbox.py, which starts the child, needs 5.4).
"""

import ctypes
import errno
import os
import signal
import struct

MACHINE = "x86_64"
AUDIT_ARCH_X86_64 = 0xC000003E
PR_SET_PDEATHSIG = 1
PR_SET_DUMPABLE = 4
PR_SET_SECCOMP = 22
PR_SET_NO_NEW_PRIVS = 38
SECCOMP_MODE_FILTER = 2
# x86_64 system calls (asm/unistd_64.h) a parsing child makes once bounded (traced: write, munmap, rt_sigaction and
# exit_group; reports/evidence/T007/review-2.md), and those of their kinds on the files it has open, its memory,
# signals and time.
ALLOWED = {
    # the files it has open (its input, its answer, /dev/null), by their descriptors only
    "read": 0, "pread64": 17, "readv": 19, "write": 1, "pwrite64": 18, "writev": 20, "lseek": 8, "close": 3,
    "fstat": 5,
    # memory
    "brk": 12, "mmap": 9, "munmap": 11, "mprotect": 10, "mremap": 25, "madvise": 28,
    # signals it handles
    "rt_sigaction": 13, "rt_sigprocmask": 14, "rt_sigreturn": 15, "sigaltstack": 131,
    # time (its clocks: CLOCKS), waiting, randomness
    "gettimeofday": 96, "time": 201, "nanosleep": 35, "futex": 202, "sched_yield": 24, "getrandom": 318,
    # what it is
    "getpid": 39, "gettid": 186, "getppid": 110, "getuid": 102, "geteuid": 107, "getgid": 104, "getegid": 108,
    "getrlimit": 97, "getrusage": 98, "times": 100,
    # its end
    "exit": 60, "exit_group": 231, "restart_syscall": 219,
}  # fmt: skip
# Calls whose first argument names a process: allowed for this one only (prlimit64 also for 0, which is itself).
OWN = {"kill": 62, "rt_sigqueueinfo": 129, "tkill": 200, "tgkill": 234, "rt_tgsigqueueinfo": 297}
PRLIMIT64 = 302
# Calls whose first argument names a clock: allowed for the fixed clocks only (CLOCK_REALTIME to CLOCK_BOOTTIME; its own
# CPU clocks among them), not for a clock that names another process (its CPU time, whether it is there).
CLOCKS = {"clock_gettime": 228, "clock_getres": 229, "clock_nanosleep": 230}
FIXED_CLOCKS = tuple(range(8))
_LOAD, _EQUAL, _RETURN = 0x20, 0x15, 0x06  # BPF_LD|BPF_W|BPF_ABS, BPF_JMP|BPF_JEQ|BPF_K, BPF_RET|BPF_K
_ALLOW, _DENY, _KILL = 0x7FFF0000, 0x00050000 | errno.EPERM, 0x80000000  # SECCOMP_RET_ALLOW, _ERRNO, _KILL_PROCESS
_NUMBER, _ARCH, _FIRST = 0, 4, 16  # struct seccomp_data: nr, arch, args[0] (its low half: x86_64 is little-endian)


class Unconfined(RuntimeError):
    """A bound the kernel would not set."""


class _Program(ctypes.Structure):
    _fields_ = (("len", ctypes.c_ushort), ("filter", ctypes.c_void_p))  # struct sock_fprog


def program(own: int) -> list[tuple[int, int, int, int]]:
    """The seccomp filter for process `own`, as (code, jump if true, jump if false, k) BPF instructions."""
    code = [(_LOAD, 0, 0, _ARCH), (_EQUAL, 1, 0, AUDIT_ARCH_X86_64), (_RETURN, 0, 0, _KILL), (_LOAD, 0, 0, _NUMBER)]
    for number in ALLOWED.values():
        code += [(_EQUAL, 0, 1, number), (_RETURN, 0, 0, _ALLOW)]
    restricted = [
        *((number, (own,)) for number in OWN.values()),
        (PRLIMIT64, (0, own)),
        *((number, FIXED_CLOCKS) for number in CLOCKS.values()),
    ]
    for number, mine in restricted:
        # the number's own block: its first argument against each of `mine`, then refused (allowed at its end)
        code.append((_EQUAL, 0, len(mine) + 3, number))
        code.append((_LOAD, 0, 0, _FIRST))
        code += [(_EQUAL, len(mine) - index, 0, value) for index, value in enumerate(mine)]
        code += [(_RETURN, 0, 0, _DENY), (_RETURN, 0, 0, _ALLOW)]
    return [*code, (_RETURN, 0, 0, _DENY)]


def confine(parent: int) -> None:
    """Both steps at once (tie, then seal): for a child with nothing to read or load in between."""
    tie(parent)
    seal()


def tie(parent: int) -> None:
    """This process dies with `parent`, which started it, and cannot be dumped (see the module's docstring)."""
    libc = ctypes.CDLL(None, use_errno=True)
    _prctl(libc, PR_SET_PDEATHSIG, signal.SIGKILL)
    if os.getppid() != parent:  # it ended before the signal was set: none will come
        raise Unconfined("the process that started it has ended")
    _prctl(libc, PR_SET_DUMPABLE, 0)


def seal() -> None:
    """no_new_privs and the seccomp filter on this process (see the module's docstring)."""
    if os.uname().machine != MACHINE:
        raise Unconfined("no system call list for this machine")
    libc = ctypes.CDLL(None, use_errno=True)
    _prctl(libc, PR_SET_NO_NEW_PRIVS, 1)
    instructions = b"".join(struct.pack("=HBBI", *op) for op in program(os.getpid()))  # struct sock_filter, each
    code = ctypes.create_string_buffer(instructions, len(instructions))
    filtered = _Program(len(instructions) // 8, ctypes.cast(code, ctypes.c_void_p))
    _prctl(libc, PR_SET_SECCOMP, SECCOMP_MODE_FILTER, ctypes.addressof(filtered))


def _prctl(libc: ctypes.CDLL, option: int, value: int, pointer: int = 0) -> None:
    if libc.prctl(ctypes.c_int(option), ctypes.c_ulong(value), ctypes.c_ulong(pointer), *[ctypes.c_ulong(0)] * 2) < 0:
        raise Unconfined(f"prctl {option}: {os.strerror(ctypes.get_errno())}")
