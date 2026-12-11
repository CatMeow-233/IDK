from __future__ import annotations

import subprocess
import textwrap
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

from sanitizer_support import make_project, make_spec

from leanc.backends.sanitizer.ownership_build import build_trace_binary
from leanc.backends.sanitizer.ownership_replay import replay_env
from leanc.backends.sanitizer.plan import sanitizer_env, sanitizer_plan
from leanc.foundation.runner import minimal_env
from leanc.toolchain.context import make_context

RUN_TIMEOUT_S = 60
MEMORY_MB = 1024
LOG_NAME = "ownership.log"
PLAIN_REPORT_OPTION = ":color=never"
TRACED_CASE = {"name": "process", "args": ["quiet"], "expect_stdout": ""}
PLAN = sanitizer_plan(make_spec([TRACED_CASE]).tests.sanitizers)

PROCESS_SRC = textwrap.dedent(
    """\
    #include <stdlib.h>
    #include "f.h"

    int f(int n)
    {
        if (n == 1) {
            char *lost = malloc(24);
            if (lost) lost[0] = 1;
            return 0;
        }
        return n + 32;
    }
    """
)

PROCESS_DRIVER = textwrap.dedent(
    """\
    #define _GNU_SOURCE
    #include <errno.h>
    #include <fcntl.h>
    #include <pthread.h>
    #include <signal.h>
    #include <stdint.h>
    #include <stdio.h>
    #include <stdlib.h>
    #include <string.h>
    #include <sys/time.h>
    #include <sys/wait.h>
    #include <unistd.h>
    #include "f.h"

    static volatile sig_atomic_t handler_calls;
    static volatile int sink;

    static void report(const char *name, int seen, int want)
    {
        printf("%s %s\\n", name, seen == want ? "kept" : "clobbered");
    }

    static void arm_probe(void)
    {
        sink = f(0);
    }

    static int errno_case(void)
    {
        f(1);
        errno = ERANGE;
        arm_probe();
        report("exit_hook", errno, ERANGE);
        errno = EILSEQ;
        void *block = malloc(8);
        report("malloc", errno, EILSEQ);
        arm_probe();
        errno = EILSEQ;
        free(block);
        report("free", errno, EILSEQ);
        arm_probe();
        errno = 0;
        void *huge = malloc(SIZE_MAX / 2);
        report("malloc_enomem", huge == NULL ? errno : 0, ENOMEM);
        arm_probe();
        errno = 0;
        void *wide = calloc(SIZE_MAX / 2, 4);
        report("calloc_enomem", wide == NULL ? errno : 0, ENOMEM);
        void *kept = malloc(4);
        arm_probe();
        errno = 0;
        void *grown = realloc(kept, SIZE_MAX / 2);
        report("realloc_enomem", grown == NULL ? errno : 0, ENOMEM);
        free(kept);
        return 0;
    }

    static int fork_case(void)
    {
        sink = f(0);
        pid_t child = fork();
        if (child == 0) {
            sink = f(0);
            _exit(0);
        }
        int status = 0;
        waitpid(child, &status, 0);
        sink = f(0);
        return 0;
    }

    static int fork_child_only_case(void)
    {
        pid_t child = fork();
        if (child == 0) {
            f(1);
            sink = f(0);
            exit(0);
        }
        int status = 0;
        waitpid(child, &status, 0);
        return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
    }

    static int fork_first_both_case(void)
    {
        pid_t child = fork();
        if (child == 0) {
            sink = f(0);
            _exit(0);
        }
        int status = 0;
        waitpid(child, &status, 0);
        sink = f(0);
        return 0;
    }

    static int exec_case(char *self)
    {
        sink = f(0);
        char *argv[] = {self, "quiet", NULL};
        execv("/proc/self/exe", argv);
        return 1;
    }

    static void *worker(void *unused)
    {
        (void)unused;
        sink = f(0);
        return NULL;
    }

    static int thread_case(void)
    {
        pthread_t thread;
        sink = f(0);
        if (pthread_create(&thread, NULL, worker, NULL) != 0) return 1;
        for (int i = 0; i < 20000; ++i) sink = f(0);
        pthread_join(thread, NULL);
        return 0;
    }

    static void on_alarm(int signo)
    {
        (void)signo;
        sink = f(0);
        ++handler_calls;
    }

    static int signal_case(void)
    {
        struct sigaction action;
        memset(&action, 0, sizeof action);
        action.sa_handler = on_alarm;
        sigaction(SIGALRM, &action, NULL);
        struct itimerval every = {{0, 100}, {0, 100}};
        setitimer(ITIMER_REAL, &every, NULL);
        while (handler_calls < 300) sink = f(0);
        struct itimerval off = {{0, 0}, {0, 0}};
        setitimer(ITIMER_REAL, &off, NULL);
        printf("handler_calls=%d\\n", (int)handler_calls);
        return 0;
    }

    static int fd_reuse_case(void)
    {
        static const char payload[] = "payload\\n";
        char back[sizeof payload] = {0};
        sink = f(0);
        for (int fd = 3; fd < 16; ++fd) close(fd);
        int out = open("program_output.txt", O_RDWR | O_CREAT | O_TRUNC, 0600);
        sink = f(0);
        f(1);
        if (write(out, payload, sizeof payload - 1) != (ssize_t)(sizeof payload - 1)) return 1;
        lseek(out, 0, SEEK_SET);
        ssize_t got = read(out, back, sizeof back);
        printf("output fd=%d readback %s\\n", out, got == (ssize_t)(sizeof payload - 1) && memcmp(back, payload, sizeof payload - 1) == 0 ? "ok" : "mismatch");
        return 0;
    }

    int main(int argc, char **argv)
    {
        setvbuf(stdout, NULL, _IONBF, 0);
        const char *mode = argc > 1 ? argv[1] : "quiet";
        if (strcmp(mode, "errno") == 0) return errno_case();
        if (strcmp(mode, "fork") == 0) return fork_case();
        if (strcmp(mode, "fork_child_only") == 0) return fork_child_only_case();
        if (strcmp(mode, "fork_first_both") == 0) return fork_first_both_case();
        if (strcmp(mode, "exec") == 0) return exec_case(argv[0]);
        if (strcmp(mode, "thread") == 0) return thread_case();
        if (strcmp(mode, "signal") == 0) return signal_case();
        if (strcmp(mode, "fd_reuse") == 0) return fd_reuse_case();
        return 0;
    }
    """
)


@dataclass(frozen=True)
class TraceRunResult:
    stdout: str
    stderr: str
    log: str | None


def build_process_binary(root: Path) -> Path:
    project = make_project(root, PROCESS_SRC, PROCESS_DRIVER)
    ctx = make_context(make_spec([TRACED_CASE]), project, project / ".leanc" / "runs" / "r1")
    build = build_trace_binary(ctx, PLAN, Path(ctx.build_dir) / "ownership")
    assert build.binary is not None, build.problem
    return build.binary


def trace_env(log: Path, probed: list[int] | None = None, plain_reports: bool = True) -> dict[str, str]:
    env = minimal_env(replay_env(SimpleNamespace(env=sanitizer_env(PLAN, MEMORY_MB, None)), log, probed))
    if not plain_reports:
        env = {name: value.replace(PLAIN_REPORT_OPTION, "") for name, value in env.items()}
    return env


def run_traced(
    binary: Path,
    mode: str,
    log: Path,
    probed: list[int] | None = None,
    plain_reports: bool = True,
    preexec: Callable[[], None] | None = None,
) -> TraceRunResult:
    proc = subprocess.run(
        [str(binary), mode],
        cwd=log.parent,
        env=trace_env(log, probed, plain_reports),
        capture_output=True,
        text=True,
        timeout=RUN_TIMEOUT_S,
        preexec_fn=preexec,
        check=False,
    )
    return TraceRunResult(proc.stdout, proc.stderr, log.read_text() if log.is_file() else None)
