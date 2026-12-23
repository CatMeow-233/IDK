#define _GNU_SOURCE

#include <fcntl.h>
#include <sanitizer/common_interface_defs.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

enum replay_exit {
    REPLAY_FINISHED = 60,
    REPLAY_CONTRADICTION = 61,
    REPLAY_ASSUMPTION_FAILED = 62,
    REPLAY_INPUT_MISSING = 63,
    REPLAY_INPUT_LEFT = 64,
    REPLAY_OTHER_INPUT = 65,
    REPLAY_ALLOCATION_FAILED = 66,
    REPLAY_RUNTIME_STOPPED = 67
};
enum input_kind { INPUT_BYTES = 0, INPUT_UNKNOWN = 1, INPUT_NULL_POINTER = 2 };
enum { ALLOCATION_ID = 0, MAX_INPUT_BYTES = 4 * 1024 * 1024 };

static const char FAILED_CHECK_MARKER[] = "LEANC-REPLAY-FAILED";

struct input_header {
    uint32_t id;
    uint32_t kind;
    uint64_t size;
};

void *__real_malloc(size_t size);
void *__real_calloc(size_t count, size_t size);
void *__real_realloc(void *old, size_t size);

static unsigned char inputs[MAX_INPUT_BYTES];
static size_t length;
static size_t position;
static int error_reported;
static int report_fd;

void __asan_on_error(void)
{
    error_reported = 1;
}

void __ubsan_on_report(void)
{
    error_reported = 1;
}

static void end_at_a_sanitizer_death(void)
{
    _exit(error_reported ? REPLAY_CONTRADICTION : REPLAY_RUNTIME_STOPPED);
}

static void keep_reports_apart_from_the_output_of_the_program(void)
{
    int nowhere = open("/dev/null", O_WRONLY | O_CLOEXEC);
    report_fd = fcntl(STDERR_FILENO, F_DUPFD_CLOEXEC, STDERR_FILENO + 1);
    if (nowhere < 0 || report_fd < 0 || dup2(nowhere, STDOUT_FILENO) < 0 || dup2(nowhere, STDERR_FILENO) < 0) {
        _exit(REPLAY_RUNTIME_STOPPED);
    }
    __sanitizer_set_report_fd((void *)(intptr_t)report_fd);
}

__attribute__((constructor)) static void read_the_inputs(void)
{
    ssize_t count;
    keep_reports_apart_from_the_output_of_the_program();
    __sanitizer_set_death_callback(end_at_a_sanitizer_death);
    while (length < sizeof inputs && (count = read(STDIN_FILENO, inputs + length, sizeof inputs - length)) > 0) {
        length += (size_t)count;
    }
}

__attribute__((destructor)) static void end_of_the_harness(void)
{
    _exit(position == length ? REPLAY_FINISHED : REPLAY_INPUT_LEFT);
}

static struct input_header next_input(uint32_t id)
{
    struct input_header found;
    if (length - position < sizeof found) {
        _exit(REPLAY_INPUT_MISSING);
    }
    memcpy(&found, inputs + position, sizeof found);
    position += sizeof found;
    if (found.id != id) {
        _exit(REPLAY_OTHER_INPUT);
    }
    return found;
}

static void take_bytes(struct input_header input, void *target, size_t size)
{
    if (input.kind != INPUT_BYTES) {
        memset(target, 0, size);
        return;
    }
    if (input.size != size || size > length - position) {
        _exit(REPLAY_OTHER_INPUT);
    }
    memcpy(target, inputs + position, size);
    position += size;
}

void leanc_replay_input(unsigned id, void *target, unsigned long size)
{
    take_bytes(next_input(id), target, size);
}

static void *succeeded(void *result)
{
    if (result == NULL) {
        _exit(REPLAY_ALLOCATION_FAILED);
    }
    return result;
}

void *__wrap_malloc(size_t size)
{
    struct input_header input = next_input(ALLOCATION_ID);
    void *result;
    if (input.kind == INPUT_NULL_POINTER) {
        return NULL;
    }
    result = succeeded(__real_malloc(size));
    take_bytes(input, result, size);
    return result;
}

void *__wrap_calloc(size_t count, size_t size)
{
    return next_input(ALLOCATION_ID).kind == INPUT_NULL_POINTER ? NULL : succeeded(__real_calloc(count, size));
}

void *__wrap_realloc(void *old, size_t size)
{
    return next_input(ALLOCATION_ID).kind == INPUT_NULL_POINTER ? NULL : succeeded(__real_realloc(old, size));
}

static void assume(_Bool holds)
{
    if (!holds) {
        _exit(REPLAY_ASSUMPTION_FAILED);
    }
}

void __CPROVER_assume(_Bool holds)
{
    assume(holds);
}

void __VERIFIER_assume(int holds)
{
    assume(holds != 0);
}

void __CPROVER_assert(_Bool holds, const char *text)
{
    if (!holds) {
        dprintf(report_fd, "%s ::%s\n", FAILED_CHECK_MARKER, text);
        _exit(REPLAY_CONTRADICTION);
    }
}

void __assert_fail(const char *text, const char *file, unsigned line, const char *function)
{
    (void)function;
    dprintf(report_fd, "%s %s:%u:%s\n", FAILED_CHECK_MARKER, file, line, text);
    _exit(REPLAY_CONTRADICTION);
}
