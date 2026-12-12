"""The kernel's bounds on a parsing child (T007 slice 2, ADR-055 point 4): what an audit hook (child._audit) cannot
promise, since code that does not go through Python raises no audit event (PEP 578: audit hooks are no sandbox).

`confine` sets them before the child reads its input, in this order, and raises Unconfined for any it cannot set (the
child then parses nothing):
- it dies with the process that started it (PR_SET_PDEATHSIG, SIGKILL), which must still be that process;
- no_new_privs, then Landlock: of the files there are it may read only those under the directories it is given (the
  interpreter's own code: child.runtime), and it may write, make, remove, rename, link or run none, anywhere. What it
  had open already (its input, its answer) it keeps;
- seccomp: of the system calls only those a Python process needs to read its code and input, compute and write its
  answer (ALLOWED); a signal or a resource limit only for itself (OWN); no socket, no process or thread started, no
  program run, nothing that reaches another process (ptrace, process_vm, pidfd, perf) or gets around the filter
  (io_uring), no prctl (PR_SET_PDEATHSIG stays). Any other call fails with EPERM; a call in another ABI kills it.
Linux 5.13 or later with Landlock enabled, on x86_64 (the system call numbers are x86_64's): on any other machine it
raises Unconfined.
"""

import ctypes
import errno
import os
import signal
import struct
from collections.abc import Iterable

MACHINE = "x86_64"
AUDIT_ARCH_X86_64 = 0xC000003E
PR_SET_PDEATHSIG = 1
PR_SET_SECCOMP = 22
PR_SET_NO_NEW_PRIVS = 38
SECCOMP_MODE_FILTER = 2
CREATE_RULESET, ADD_RULE, RESTRICT_SELF = 444, 445, 446  # landlock_create_ruleset, _add_rule, _restrict_self
RULESET_VERSION = 1 << 0  # LANDLOCK_CREATE_RULESET_VERSION: the ABI the kernel has
PATH_BENEATH = 1  # LANDLOCK_RULE_PATH_BENEATH
READ = 1 << 2 | 1 << 3  # LANDLOCK_ACCESS_FS_READ_FILE, LANDLOCK_ACCESS_FS_READ_DIR
FS_RIGHTS = {1: 13, 2: 14, 3: 15, 4: 15}  # how many filesystem rights each Landlock ABI has; 5 and later: 16
# x86_64 system calls (asm/unistd_64.h) a parsing child makes once bounded.
ALLOWED = {
    # files open already, and the runtime's (Landlock decides which)
    "read": 0, "pread64": 17, "readv": 19, "preadv": 295, "preadv2": 327, "write": 1, "pwrite64": 18, "writev": 20,
    "lseek": 8, "close": 3, "dup": 32, "dup2": 33, "dup3": 292, "fcntl": 72, "ioctl": 16, "fadvise64": 221,
    "open": 2, "openat": 257, "stat": 4, "fstat": 5, "lstat": 6, "newfstatat": 262, "statx": 332, "statfs": 137,
    "fstatfs": 138, "access": 21, "faccessat": 269, "faccessat2": 439, "readlink": 89, "readlinkat": 267,
    "getdents64": 217, "getcwd": 79,
    # memory
    "brk": 12, "mmap": 9, "munmap": 11, "mprotect": 10, "mremap": 25, "madvise": 28,
    # signals it handles
    "rt_sigaction": 13, "rt_sigprocmask": 14, "rt_sigreturn": 15, "sigaltstack": 131,
    # time, waiting, randomness
    "clock_gettime": 228, "clock_getres": 229, "gettimeofday": 96, "time": 201, "nanosleep": 35,
    "clock_nanosleep": 230, "futex": 202, "sched_yield": 24, "getrandom": 318,
    # what it is
    "getpid": 39, "gettid": 186, "getppid": 110, "getuid": 102, "geteuid": 107, "getgid": 104, "getegid": 108,
    "uname": 63, "getrlimit": 97, "getrusage": 98, "times": 100,
    # its end
    "exit": 60, "exit_group": 231, "restart_syscall": 219,
}  # fmt: skip
# Calls whose first argument names a process: allowed for this one only (prlimit64 also for 0, which is itself).
OWN = {"kill": 62, "rt_sigqueueinfo": 129, "tkill": 200, "tgkill": 234, "rt_tgsigqueueinfo": 297}
PRLIMIT64 = 302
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
    for number, mine in [*((number, (own,)) for number in OWN.values()), (PRLIMIT64, (0, own))]:
        # the number's own block: its first argument against each of `mine`, then refused (allowed at its end)
        code.append((_EQUAL, 0, len(mine) + 3, number))
        code.append((_LOAD, 0, 0, _FIRST))
        code += [(_EQUAL, len(mine) - index, 0, value) for index, value in enumerate(mine)]
        code += [(_RETURN, 0, 0, _DENY), (_RETURN, 0, 0, _ALLOW)]
    return [*code, (_RETURN, 0, 0, _DENY)]


def confine(parent: int, readable: Iterable[str]) -> None:
    """The kernel's bounds on this process, started by `parent`, reading under `readable` (see the module's
    docstring)."""
    if os.uname().machine != MACHINE:
        raise Unconfined("no system call list for this machine")
    libc = ctypes.CDLL(None, use_errno=True)
    libc.syscall.restype = ctypes.c_long
    _prctl(libc, PR_SET_PDEATHSIG, signal.SIGKILL)
    if os.getppid() != parent:  # it ended before the signal was set: none will come
        raise Unconfined("the process that started it has ended")
    _prctl(libc, PR_SET_NO_NEW_PRIVS, 1)
    _landlock(libc, readable)
    instructions = b"".join(struct.pack("=HBBI", *op) for op in program(os.getpid()))  # struct sock_filter, each
    code = ctypes.create_string_buffer(instructions, len(instructions))
    filtered = _Program(len(instructions) // 8, ctypes.cast(code, ctypes.c_void_p))
    _prctl(libc, PR_SET_SECCOMP, SECCOMP_MODE_FILTER, ctypes.addressof(filtered))


def _prctl(libc: ctypes.CDLL, option: int, value: int, pointer: int = 0) -> None:
    if libc.prctl(ctypes.c_int(option), ctypes.c_ulong(value), ctypes.c_ulong(pointer), *[ctypes.c_ulong(0)] * 2) < 0:
        raise Unconfined(f"prctl {option}: {os.strerror(ctypes.get_errno())}")


def _syscall(libc: ctypes.CDLL, number: int, *args: object) -> int:
    result = int(libc.syscall(ctypes.c_long(number), *args))
    if result < 0:
        raise Unconfined(f"system call {number}: {os.strerror(ctypes.get_errno())}")
    return result


def _landlock(libc: ctypes.CDLL, readable: Iterable[str]) -> None:
    abi = _syscall(libc, CREATE_RULESET, None, ctypes.c_size_t(0), ctypes.c_uint32(RULESET_VERSION))
    handled = (1 << FS_RIGHTS.get(abi, 16)) - 1  # every right the kernel knows: none granted but READ below
    attributes = ctypes.create_string_buffer(struct.pack("=Q", handled), 8)  # struct landlock_ruleset_attr
    ruleset = _syscall(libc, CREATE_RULESET, attributes, ctypes.c_size_t(8), ctypes.c_uint32(0))
    try:
        for path in readable:
            beneath = os.open(path, os.O_PATH | os.O_DIRECTORY | os.O_CLOEXEC)
            try:
                rule = ctypes.create_string_buffer(struct.pack("=Qi", READ, beneath), 12)  # landlock_path_beneath_attr
                _syscall(libc, ADD_RULE, ctypes.c_int(ruleset), ctypes.c_int(PATH_BENEATH), rule, ctypes.c_uint32(0))
            finally:
                os.close(beneath)
        _syscall(libc, RESTRICT_SELF, ctypes.c_int(ruleset), ctypes.c_uint32(0))
    finally:
        os.close(ruleset)
