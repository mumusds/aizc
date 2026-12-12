"""The seccomp filter a parsing child sets on itself (T007 slice 2, ADR-055 point 4; confine.py), run here on the
system calls it is asked about as the kernel runs it: classic BPF over struct seccomp_data. That the kernel enforces it
is tests/security/test_content_sandbox.py."""

import errno
import struct

import pytest

from app.content import confine

OWN = 4242
OTHER = 4243
I386 = 0x40000003  # AUDIT_ARCH_I386: the 32-bit system calls an x86_64 process can still make (int 0x80)
# x86_64 numbers (asm/unistd_64.h) of calls a parsing child never makes
REFUSED = {
    "socket": 41, "connect": 42, "socketpair": 53, "clone": 56, "fork": 57, "vfork": 58, "execve": 59,
    "ptrace": 101, "prctl": 157, "process_vm_readv": 310, "process_vm_writev": 311, "execveat": 322,
    "perf_event_open": 298, "pidfd_send_signal": 424, "io_uring_setup": 425, "io_uring_enter": 426,
    "io_uring_register": 427, "pidfd_open": 434, "clone3": 435, "pidfd_getfd": 438, "unlink": 87, "rename": 82,
    "mkdir": 83, "setpriority": 141, "sched_setaffinity": 203, "keyctl": 250, "unshare": 272, "bpf": 321,
    # a file by its name: opened, or whether it is there, its size, its times, where it leads (R2-F02, R2-F03)
    "open": 2, "openat": 257, "openat2": 437, "creat": 85, "stat": 4, "lstat": 6, "newfstatat": 262, "statx": 332,
    "access": 21, "faccessat": 269, "faccessat2": 439, "readlink": 89, "readlinkat": 267, "statfs": 137,
    "getdents64": 217, "getcwd": 79, "chdir": 80, "truncate": 76, "ftruncate": 77,
    # what a descriptor's fcntl or ioctl could reach: a signal to another process (F_SETOWN), a file's flags (R2-F01)
    "fcntl": 72, "ioctl": 16,
}  # fmt: skip
OWN_ONLY = {"kill": 62, "rt_sigqueueinfo": 129, "tkill": 200, "tgkill": 234, "rt_tgsigqueueinfo": 297}
CLOCKS = {"clock_gettime": 228, "clock_getres": 229, "clock_nanosleep": 230}
PRLIMIT64 = 302
ALLOW = 0x7FFF0000
DENY = 0x00050000 | errno.EPERM  # SECCOMP_RET_ERRNO with EPERM
KILL = 0x80000000  # SECCOMP_RET_KILL_PROCESS


def verdict(number: int, first: int = 0, arch: int = confine.AUDIT_ARCH_X86_64) -> int:
    """What the filter answers to system call `number` with `first` as its first argument."""
    data = struct.pack("<iIQ6Q", number, arch, 0, first, 0, 0, 0, 0, 0)  # struct seccomp_data
    program = confine.program(OWN)
    at, accumulator = 0, 0
    while True:
        code, jump_true, jump_false, k = program[at]
        if code == 0x20:  # BPF_LD | BPF_W | BPF_ABS
            accumulator = struct.unpack_from("<I", data, k)[0]
            at += 1
        elif code == 0x15:  # BPF_JMP | BPF_JEQ | BPF_K
            at += 1 + (jump_true if accumulator == k else jump_false)
        elif code == 0x06:  # BPF_RET | BPF_K
            return k
        else:
            raise AssertionError(f"an instruction the filter does not use: {code:#x}")


def test_the_calls_it_lists_are_let_through() -> None:
    assert confine.ALLOWED, "a list, not nothing"
    assert {verdict(number) for number in confine.ALLOWED.values()} == {ALLOW}


@pytest.mark.parametrize(("name", "number"), sorted(REFUSED.items()))
def test_any_other_call_fails(name: str, number: int) -> None:
    assert name not in confine.ALLOWED
    assert verdict(number) == DENY


def test_a_call_in_the_x32_abi_fails() -> None:
    assert verdict(0x40000000 | confine.ALLOWED["read"]) == DENY


@pytest.mark.parametrize("number", [confine.ALLOWED["read"], REFUSED["socket"]])
def test_a_call_in_another_abi_kills_it(number: int) -> None:
    assert verdict(number, arch=I386) == KILL


@pytest.mark.parametrize(("name", "number"), sorted(OWN_ONLY.items()))
def test_a_signal_goes_to_itself_only(name: str, number: int) -> None:
    assert verdict(number, OWN) == ALLOW
    assert verdict(number, OTHER) == DENY
    assert verdict(number, 0) == DENY  # its group
    assert verdict(number, 2**32 - OWN) == DENY  # -OWN: the group OWN leads
    assert verdict(number, 2**32 - 1) == DENY  # -1: every process it may signal


def test_a_resource_limit_is_its_own_only() -> None:
    assert verdict(PRLIMIT64, 0) == ALLOW  # 0 is itself
    assert verdict(PRLIMIT64, OWN) == ALLOW
    assert verdict(PRLIMIT64, OTHER) == DENY


@pytest.mark.parametrize(("name", "number"), sorted(CLOCKS.items()))
def test_a_clock_is_one_of_the_fixed_ones(name: str, number: int) -> None:
    """CLOCK_REALTIME to CLOCK_BOOTTIME (its own CPU clocks among them); no other, and no process's CPU clock, which
    is named by the process's id (R3-F03)."""
    assert name not in confine.ALLOWED
    assert {verdict(number, clock) for clock in range(8)} == {ALLOW}
    assert verdict(number, 8) == DENY  # CLOCK_REALTIME_ALARM
    assert verdict(number, 11) == DENY  # CLOCK_TAI
    assert verdict(number, ((~OTHER) << 3 | 2) & 0xFFFFFFFF) == DENY  # another process's CPU clock
    assert verdict(number, ((~OWN) << 3 | 2) & 0xFFFFFFFF) == DENY  # its own, by its id: CLOCK_PROCESS_CPUTIME_ID
