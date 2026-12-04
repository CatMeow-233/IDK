#define _POSIX_C_SOURCE 200809L
#define _DEFAULT_SOURCE

#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <sanitizer/lsan_interface.h>
#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>

#define NOT_INSTRUMENTED __attribute__((no_instrument_function))

enum { LINE_CAPACITY = 192, MAX_PROBED_EXITS = 64, HIGHEST_LOG_FD_LIMIT = 1024, DEAD_STACK_BYTES = 6144 };
enum trace_state { TRACE_UNINITIALISED, TRACE_ACTIVE, TRACE_DISABLED };

static const char LOG_PATH_ENV[] = "LEANC_OWNERSHIP_LOG";
static const char PROBED_EXITS_ENV[] = "LEANC_OWNERSHIP_CHECKS";
static const char CHECK_MARKER[] = "LEANC-OWNERSHIP-CHECK";
static const char LOG_WRITE_FAILED_MARKER[] = "LEANC-OWNERSHIP-LOG-WRITE-FAILED";
static const char LOG_OPEN_FAILED_LINE[] = "\nLEANC-OWNERSHIP-LOG-OPEN-FAILED\n";
static const char REENTERED_LINE[] = "S\n";
static const int LOG_OPEN_FLAGS = O_WRONLY | O_CREAT | O_EXCL | O_APPEND | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK;
static const char HEX_DIGITS[] = "0123456789abcdef";

void *__real_malloc(size_t size);
void *__real_calloc(size_t count, size_t size);
void *__real_realloc(void *pointer, size_t size);
void __real_free(void *pointer);
extern const char __executable_start;
extern const char _end;

struct trace_line {
    char text[LINE_CAPACITY];
    size_t length;
};

static enum trace_state state = TRACE_UNINITIALISED;
static int log_fd = -1;
static int log_write_failed;
static volatile sig_atomic_t inside_runtime;
static volatile sig_atomic_t reentry_marked;
static pid_t *claimed_pid;
static unsigned long next_exit_ordinal = 1;
static unsigned long probed_exits[MAX_PROBED_EXITS];
static size_t probed_exit_count;
static unsigned long pending_after_probe;
static pthread_t tracing_thread;

static void NOT_INSTRUMENTED append_char(struct trace_line *line, char c)
{
    if (line->length + 1 < LINE_CAPACITY) {
        line->text[line->length++] = c;
    }
}

static void NOT_INSTRUMENTED append_text(struct trace_line *line, const char *text)
{
    while (*text) {
        append_char(line, *text++);
    }
}

static void NOT_INSTRUMENTED append_hex(struct trace_line *line, uintptr_t value)
{
    char digits[2 * sizeof value];
    size_t count = 0;
    do {
        digits[count++] = HEX_DIGITS[value & 15u];
        value >>= 4;
    } while (value);
    append_char(line, ' ');
    append_text(line, "0x");
    while (count) {
        append_char(line, digits[--count]);
    }
}

static void NOT_INSTRUMENTED append_decimal(struct trace_line *line, unsigned long value)
{
    char digits[24];
    size_t count = 0;
    do {
        digits[count++] = (char)('0' + value % 10u);
        value /= 10u;
    } while (value);
    append_char(line, ' ');
    while (count) {
        append_char(line, digits[--count]);
    }
}

static uintptr_t NOT_INSTRUMENTED image_offset(const void *address)
{
    uintptr_t value = (uintptr_t)address;
    if (value < (uintptr_t)&__executable_start || value >= (uintptr_t)&_end) {
        return 0;
    }
    return value - (uintptr_t)&__executable_start;
}

static int NOT_INSTRUMENTED write_line(int fd, const struct trace_line *line)
{
    size_t written = 0;
    while (written < line->length) {
        ssize_t step = write(fd, line->text + written, line->length - written);
        if (step <= 0) {
            return 0;
        }
        written += (size_t)step;
    }
    return 1;
}

static void NOT_INSTRUMENTED stop_after_log_write_failure(void)
{
    struct trace_line marker = {.length = 0};
    log_write_failed = 1;
    state = TRACE_DISABLED;
    append_char(&marker, '\n');
    append_text(&marker, LOG_WRITE_FAILED_MARKER);
    append_char(&marker, '\n');
    if (STDERR_FILENO != log_fd) {
        write_line(STDERR_FILENO, &marker);
    }
}

static void NOT_INSTRUMENTED emit(int fd, struct trace_line *line)
{
    append_char(line, '\n');
    if (fd < 0 || (fd == log_fd && log_write_failed)) {
        return;
    }
    if (!write_line(fd, line) && fd == log_fd) {
        stop_after_log_write_failure();
    }
}

static void NOT_INSTRUMENTED load_probed_exits(void)
{
    const char *cursor = getenv(PROBED_EXITS_ENV);
    while (cursor && *cursor && probed_exit_count < MAX_PROBED_EXITS) {
        unsigned long ordinal = 0;
        int digits = 0;
        while (*cursor >= '0' && *cursor <= '9' && digits < 12) {
            ordinal = ordinal * 10u + (unsigned long)(*cursor - '0');
            ++cursor;
            ++digits;
        }
        if (digits) {
            probed_exits[probed_exit_count++] = ordinal;
        }
        if (*cursor != ',') {
            return;
        }
        ++cursor;
    }
}

static void NOT_INSTRUMENTED write_constant(int fd, const char *text, size_t length)
{
    size_t written = 0;
    while (written < length) {
        ssize_t step = write(fd, text + written, length - written);
        if (step <= 0) {
            return;
        }
        written += (size_t)step;
    }
}

static int NOT_INSTRUMENTED open_fresh_regular_log(const char *path)
{
    struct stat info;
    int fd = open(path, LOG_OPEN_FLAGS, 0600);
    if (fd < 0) {
        return -1;
    }
    if (fstat(fd, &info) != 0 || !S_ISREG(info.st_mode)) {
        close(fd);
        return -1;
    }
    return fd;
}

static int NOT_INSTRUMENTED highest_log_fd(void)
{
    struct rlimit limit;
    if (getrlimit(RLIMIT_NOFILE, &limit) != 0 || limit.rlim_cur == 0) {
        return -1;
    }
    rlim_t cap = limit.rlim_cur < HIGHEST_LOG_FD_LIMIT ? limit.rlim_cur : HIGHEST_LOG_FD_LIMIT;
    return (int)cap - 1;
}

static int NOT_INSTRUMENTED move_out_of_program_range(int fd)
{
    int target = highest_log_fd();
    if (target <= fd) {
        return fd;
    }
    int moved = fcntl(fd, F_DUPFD_CLOEXEC, target);
    if (moved < 0) {
        return fd;
    }
    close(fd);
    return moved;
}

static int NOT_INSTRUMENTED open_log(const char *path)
{
    int fd = open_fresh_regular_log(path);
    if (fd < 0) {
        write_constant(STDERR_FILENO, LOG_OPEN_FAILED_LINE, sizeof LOG_OPEN_FAILED_LINE - 1);
        return -1;
    }
    return move_out_of_program_range(fd);
}

static pid_t *NOT_INSTRUMENTED map_process_claim(void)
{
    void *page = mmap(NULL, sizeof(pid_t), PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
    return page == MAP_FAILED ? NULL : page;
}

static int NOT_INSTRUMENTED start_log(const char *path)
{
    claimed_pid = map_process_claim();
    if (!claimed_pid) {
        write_constant(STDERR_FILENO, LOG_OPEN_FAILED_LINE, sizeof LOG_OPEN_FAILED_LINE - 1);
        return -1;
    }
    return open_log(path);
}

static int NOT_INSTRUMENTED tracing_active(void)
{
    if (state == TRACE_UNINITIALISED) {
        const char *path = getenv(LOG_PATH_ENV);
        log_fd = path ? start_log(path) : -1;
        load_probed_exits();
        state = log_fd >= 0 ? TRACE_ACTIVE : TRACE_DISABLED;
    }
    return state == TRACE_ACTIVE;
}

__attribute__((constructor)) static void NOT_INSTRUMENTED initialise_before_main(void)
{
    volatile int caller_errno = errno;
    (void)tracing_active();
    errno = caller_errno;
}

static int NOT_INSTRUMENTED exit_is_probed(unsigned long ordinal)
{
    for (size_t i = 0; i < probed_exit_count; ++i) {
        if (probed_exits[i] == ordinal) {
            return 1;
        }
    }
    return 0;
}

static void NOT_INSTRUMENTED probe_reachability(unsigned long ordinal, const char *phase)
{
    struct trace_line marker = {.length = 0};
    struct trace_line record = {.length = 0};
    append_char(&marker, '\n');
    append_text(&marker, CHECK_MARKER);
    append_decimal(&marker, ordinal);
    append_char(&marker, ' ');
    append_text(&marker, phase);
    emit(STDERR_FILENO, &marker);
    int leaked = __lsan_do_recoverable_leak_check();
    append_char(&record, 'C');
    append_decimal(&record, ordinal);
    append_char(&record, ' ');
    append_text(&record, phase);
    append_decimal(&record, leaked ? 1u : 0u);
    emit(log_fd, &record);
}

static void NOT_INSTRUMENTED emit_marker_and_disable(char kind)
{
    struct trace_line line = {.length = 0};
    append_char(&line, kind);
    emit(log_fd, &line);
    state = TRACE_DISABLED;
}

static int NOT_INSTRUMENTED same_process(void)
{
    pid_t current = getpid();
    pid_t owner = 0;
    if (__atomic_compare_exchange_n(claimed_pid, &owner, current, 0, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST) || owner == current) {
        return 1;
    }
    emit_marker_and_disable('P');
    return 0;
}

static void NOT_INSTRUMENTED mark_reentry(void)
{
    if (!reentry_marked) {
        reentry_marked = 1;
        write_constant(log_fd, REENTERED_LINE, sizeof REENTERED_LINE - 1);
    }
}

static int NOT_INSTRUMENTED single_threaded(void)
{
    pthread_t current = pthread_self();
    pthread_t owner = 0;
    if (__atomic_compare_exchange_n(&tracing_thread, &owner, current, 0, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST) || pthread_equal(owner, current)) {
        return 1;
    }
    emit_marker_and_disable('T');
    return 0;
}

static int NOT_INSTRUMENTED begin_event(void)
{
    if (!tracing_active() || !same_process() || !single_threaded()) {
        return 0;
    }
    if (inside_runtime) {
        mark_reentry();
        return 0;
    }
    inside_runtime = 1;
    if (pending_after_probe) {
        unsigned long ordinal = pending_after_probe;
        pending_after_probe = 0;
        probe_reachability(ordinal, "after");
    }
    return 1;
}

static void NOT_INSTRUMENTED __attribute__((noinline, no_sanitize("address"))) clear_dead_stack(void)
{
    volatile uintptr_t area[DEAD_STACK_BYTES / sizeof(uintptr_t)];
    for (size_t i = 0; i < sizeof area / sizeof area[0]; ++i) {
        area[i] = 0;
    }
}

static void NOT_INSTRUMENTED end_event(void)
{
    inside_runtime = 0;
    if (probed_exit_count) {
        clear_dead_stack();
    }
}

static void NOT_INSTRUMENTED log_allocation(void *pointer, size_t size, const void *site)
{
    struct trace_line line = {.length = 0};
    append_char(&line, 'A');
    append_hex(&line, (uintptr_t)pointer);
    append_decimal(&line, (unsigned long)size);
    append_hex(&line, image_offset(site));
    emit(log_fd, &line);
}

void *NOT_INSTRUMENTED __wrap_malloc(size_t size)
{
    const void *site = __builtin_return_address(0);
    volatile int caller_errno = errno;
    int tracing = begin_event();
    errno = caller_errno;
    void *pointer = __real_malloc(size);
    int result_errno = errno;
    if (tracing) {
        if (pointer) {
            log_allocation(pointer, size, site);
        }
        end_event();
    }
    errno = result_errno;
    return pointer;
}

void *NOT_INSTRUMENTED __wrap_calloc(size_t count, size_t size)
{
    const void *site = __builtin_return_address(0);
    volatile int caller_errno = errno;
    int tracing = begin_event();
    errno = caller_errno;
    void *pointer = __real_calloc(count, size);
    int result_errno = errno;
    if (tracing) {
        if (pointer) {
            log_allocation(pointer, count * size, site);
        }
        end_event();
    }
    errno = result_errno;
    return pointer;
}

void *NOT_INSTRUMENTED __wrap_realloc(void *old_pointer, size_t size)
{
    const void *site = __builtin_return_address(0);
    volatile int caller_errno = errno;
    int tracing = begin_event();
    errno = caller_errno;
    void *pointer = __real_realloc(old_pointer, size);
    int result_errno = errno;
    if (tracing) {
        struct trace_line line = {.length = 0};
        append_char(&line, 'R');
        append_hex(&line, (uintptr_t)old_pointer);
        append_hex(&line, (uintptr_t)pointer);
        append_decimal(&line, (unsigned long)size);
        append_hex(&line, image_offset(site));
        emit(log_fd, &line);
        end_event();
    }
    errno = result_errno;
    return pointer;
}

void NOT_INSTRUMENTED __wrap_free(void *pointer)
{
    const void *site = __builtin_return_address(0);
    volatile int caller_errno = errno;
    int tracing = begin_event();
    errno = caller_errno;
    __real_free(pointer);
    int result_errno = errno;
    if (tracing) {
        if (pointer) {
            struct trace_line line = {.length = 0};
            append_char(&line, 'F');
            append_hex(&line, (uintptr_t)pointer);
            append_hex(&line, image_offset(site));
            emit(log_fd, &line);
        }
        end_event();
    }
    errno = result_errno;
}

void NOT_INSTRUMENTED __cyg_profile_func_enter(void *function, void *call_site)
{
    volatile int caller_errno = errno;
    if (begin_event()) {
        struct trace_line line = {.length = 0};
        append_char(&line, 'E');
        append_hex(&line, image_offset(function));
        append_hex(&line, image_offset(call_site));
        emit(log_fd, &line);
        end_event();
    }
    errno = caller_errno;
}

static void NOT_INSTRUMENTED log_exit(void *function, void *call_site)
{
    unsigned long ordinal = next_exit_ordinal++;
    struct trace_line line = {.length = 0};
    append_char(&line, 'X');
    append_decimal(&line, ordinal);
    append_hex(&line, image_offset(function));
    append_hex(&line, image_offset(call_site));
    emit(log_fd, &line);
    if (exit_is_probed(ordinal)) {
        probe_reachability(ordinal, "in");
        pending_after_probe = ordinal;
    }
}

void NOT_INSTRUMENTED __cyg_profile_func_exit(void *function, void *call_site)
{
    volatile int caller_errno = errno;
    if (begin_event()) {
        log_exit(function, call_site);
        end_event();
    }
    errno = caller_errno;
}
