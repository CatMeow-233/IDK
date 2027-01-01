#define _GNU_SOURCE

#include <fcntl.h>
#include <sanitizer/common_interface_defs.h>
#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

enum replay_exit {
    REPLAY_FINISHED = 60,
    REPLAY_CONTRADICTION = 61,
    REPLAY_ASSUMPTION_FAILED = 62,
    REPLAY_INPUT_MISSING = 63,
    REPLAY_INPUT_LEFT = 64,
    REPLAY_OTHER_INPUT = 65,
    REPLAY_ALLOCATION_FAILED = 66,
    REPLAY_NO_RESULT = 67,
    REPLAY_NOT_STARTED = 68,
    REPLAY_IMPOSSIBLE_BOOL = 69,
    REPLAY_OTHER_BLOCKS = 70
};
enum input_kind { INPUT_BYTES = 0, INPUT_UNKNOWN = 1, INPUT_NULL_POINTER = 2 };
enum leaf_kind { LEAF_SIGNED = 's', LEAF_BOOL = 'b', LEAF_FLOAT = 'f', LEAF_POINTER = 'p', LEAF_CONTINUED = '.' };
enum { KEEPS_RUNS = 1, REPLAYS_EVERY_PATH = 2, BLOCKS_MAY_BE_REMOVED = 4, NOT_ENDED_HERE = -1 };
enum { ALLOCATION_ID = 0, OF_THE_HARNESS = 4, MAX_PATHS = 1024, MAX_IDS = 4096, MAX_SEEN = 64, COPIES_AT_RANDOM = 256, MAX_RUNS_CUT_SHORT = 3 };
enum { MAX_REQUEST_BYTES = 32 << 20, MAX_LOG_BYTES = 1 << 20, MAX_SHOWN_BYTES = 8192, MAX_CHANGED_BYTES = 1 << 16 };
enum { MAX_NUMBERS = 128, MAX_KEPT_TEXT = 4 << 20, MOST_TEXT_OF_THE_NUMBERS = 128 * MAX_NUMBERS };
enum { LARGEST_MOVED = 1 << 17, STEP_ON_THE_STACK = 48, LEFT_ON_THE_STACK = 1 << 16 };
enum { POLL_NS = 20 * 1000 * 1000, MS_PER_S = 1000, US_PER_MS = 1000, NS_PER_MS = 1000 * 1000, PAGES_PER_MB = 256, DIGITS = 24 };
enum { WALL_TIME_PER_CPU_TIME = 4, CPU_CLOCK_BITS = 3, CPU_CLOCK_OF_A_PROCESS = 2 };

enum way { SMALL, NEAR_THE_OLD, TYPE_LIMIT, NEAR_A_POWER_OF_TWO, CONSTANT, COPY, RANDOM };

static const unsigned char WAYS[] = {
    SMALL, SMALL, SMALL, SMALL, NEAR_THE_OLD, NEAR_THE_OLD, TYPE_LIMIT, NEAR_A_POWER_OF_TWO,
    CONSTANT, CONSTANT, CONSTANT, CONSTANT, CONSTANT, COPY, RANDOM, RANDOM
};
static const uint64_t NOT_A_NUMBER = 0x7FF8000000000000u;
static const uint64_t END_OF_A_RUN = (uint64_t)1 << (SIGCHLD - 1);
static const size_t ANY_SIZE = SIZE_MAX, NO_BLOCK = SIZE_MAX - 1;

struct request {
    uint64_t seed;
    uint32_t paths;
    uint32_t copies;
    uint32_t constants;
    uint32_t memory_mb;
    uint32_t run_ms;
    uint32_t total_ms;
    uint32_t options;
    uint32_t place;
};
struct input_header {
    uint32_t id;
    uint32_t kind;
    uint64_t size;
};
struct input {
    struct input_header header;
    const unsigned char *bytes;
    const unsigned char *shape;
};
struct path {
    const unsigned char *start;
    const unsigned char *end;
    uint64_t leaves;
};
struct numbers {
    uint32_t count;
    struct {
        uint32_t place;
        uint64_t value;
    } list[MAX_NUMBERS];
};
struct shared_with_the_run {
    int contradicted;
    int ended_with;
    int log_is_cut;
    uint64_t reached;
    struct numbers inputs;
    struct numbers looks;
    size_t logged;
    unsigned char log[MAX_LOG_BYTES];
};

void *__real_malloc(size_t size);
void *__real_calloc(size_t count, size_t size);
void *__real_realloc(void *old, size_t size);
int __real_main(int count, char **arguments, char **environment);
void __ubsan_get_current_report_data(const char **, const char **, const char **, unsigned *, unsigned *, char **);

static _Alignas(8) unsigned char request_bytes[MAX_REQUEST_BYTES];
static struct request request;
static struct path paths[MAX_PATHS];
static const struct path *bases[MAX_PATHS];
static uint32_t base_count;
static int codes[MAX_PATHS];
static const unsigned char *constants;
static struct shared_with_the_run *shared;
static char kept_runs[MAX_KEPT_TEXT + 1];
static size_t kept_length;
static int report_fd;
static int nowhere;
static int runs_cut_short;

static const struct path *current;
static const unsigned char *position;

static int is_copy;
static int learns = 1;
static int filled_an_allocation;
static uint32_t asked_by;
static int may_have_other_blocks;
static int takes_the_last_block;
static size_t given_size;
static uint64_t random_state;
static uint64_t changed_leaf;
static uint64_t change_one_in;
static uint64_t leaf_number;
static uint32_t asked[MAX_IDS];
static const unsigned char *next_records[MAX_IDS];
static struct input last_records[MAX_IDS];
static uint64_t seen[MAX_SEEN];
static uint64_t seen_count;

static long kernel(long number, long first, long second, long third, long fourth)
{
    register long in_r10 __asm__("r10") = fourth;
    register long no_file __asm__("r8") = -1;
    register long no_offset __asm__("r9") = 0;
    long result;
    __asm__ volatile("syscall"
                     : "=a"(result)
                     : "a"(number), "D"(first), "S"(second), "d"(third), "r"(in_r10), "r"(no_file), "r"(no_offset)
                     : "rcx", "r11", "memory");
    return result;
}

static _Noreturn void end_process(int code)
{
    for (;;) {
        kernel(SYS_exit_group, code, 0, 0, 0);
    }
}

static void copy_bytes(void *target, const void *source, size_t size)
{
    for (size_t at = 0; at < size; at++) {
        ((unsigned char *)target)[at] = ((const unsigned char *)source)[at];
    }
}

static void fill_bytes(void *target, unsigned char value, size_t size)
{
    for (size_t at = 0; at < size; at++) {
        ((unsigned char *)target)[at] = value;
    }
}

static char *append(char *end, const char *text)
{
    while ((*end = *text++) != 0) {
        end++;
    }
    return end;
}

static const char *decimal(unsigned long number, char digits[DIGITS])
{
    char *at = digits + DIGITS - 1;
    *at = 0;
    do {
        *--at = (char)('0' + number % 10);
        number /= 10;
    } while (number != 0);
    return at;
}

static char *append_hex(char *end, const unsigned char *bytes, size_t size)
{
    static const char HEX[] = "0123456789abcdef";
    for (size_t at = 0; at < size; at++) {
        *end++ = HEX[bytes[at] >> 4];
        *end++ = HEX[bytes[at] & 15];
    }
    *end = 0;
    return end;
}

static void put(int file, const char *text)
{
    size_t length = 0;
    while (text[length] != 0) {
        length++;
    }
    kernel(SYS_write, file, (long)text, (long)length, 0);
}

static _Noreturn void end_run(int code)
{
    shared->ended_with = code;
    end_process(code);
}

void __asan_on_error(void)
{
    shared->contradicted = 1;
}

static int is_text(const char *text, const char *expected)
{
    while (*text != 0 && *text == *expected) {
        text++;
        expected++;
    }
    return *text == *expected;
}

void __ubsan_on_report(void)
{
    const char *kind, *text, *file;
    unsigned line, column;
    char *address;
    __ubsan_get_current_report_data(&kind, &text, &file, &line, &column, &address);
    if (filled_an_allocation && (is_text(kind, "invalid-bool-load") || is_text(kind, "invalid-enum-load"))) {
        end_run(REPLAY_IMPOSSIBLE_BOOL);
    }
    shared->contradicted = 1;
}

static void end_at_a_sanitizer_death(void)
{
    end_run(REPLAY_NO_RESULT);
}

static _Noreturn void end_at_a_failed_check(const char *file, const char *line, const char *text)
{
    const char *const PARTS[] = {"LEANC-REPLAY-FAILED ", file, ":", line, ":", text, "\n"};
    shared->contradicted = 1;
    for (size_t part = 0; part < sizeof PARTS / sizeof *PARTS; part++) {
        put(report_fd, PARTS[part]);
    }
    end_run(REPLAY_CONTRADICTION);
}

static uint64_t next_random(void)
{
    uint64_t mixed = random_state += 0x9E3779B97F4A7C15u;
    mixed = (mixed ^ (mixed >> 30)) * 0xBF58476D1CE4E5B9u;
    mixed = (mixed ^ (mixed >> 27)) * 0x94D049BB133111EBu;
    return mixed ^ (mixed >> 31);
}

static const unsigned char *read_input(const unsigned char *at, struct input *found)
{
    copy_bytes(&found->header, at, sizeof found->header);
    found->bytes = at + sizeof found->header;
    found->shape = found->bytes + found->header.size;
    return found->shape + found->header.size;
}

static int find_input(const struct path *path, uint32_t id, uint32_t number, struct input *found)
{
    const unsigned char *at = path->start;
    struct input candidate;
    int any = 0;
    uint32_t count = 0;
    while (at < path->end && !(any && count > number)) {
        at = read_input(at, &candidate);
        if (candidate.header.id == id) {
            *found = candidate;
            any = 1;
            count++;
        }
    }
    return any;
}

static int next_recorded_one(uint32_t id, struct input *found)
{
    struct input candidate;
    const unsigned char *at = next_records[id] != NULL ? next_records[id] : current->start;
    while (at < current->end) {
        at = read_input(at, &candidate);
        if (candidate.header.id == id) {
            last_records[id] = candidate;
            break;
        }
    }
    next_records[id] = at;
    *found = last_records[id];
    return found->bytes != NULL;
}

static struct input input_like_a_recorded_one(uint32_t id)
{
    struct input found;
    uint32_t number;
    if (id >= MAX_IDS) {
        end_run(REPLAY_NO_RESULT);
    }
    number = asked[id]++;
    if (!next_recorded_one(id, &found)) {
        found.header.id = id;
        found.header.kind = INPUT_UNKNOWN;
        for (uint32_t other = 0; other < request.paths && !find_input(&paths[other], id, number, &found); other++) {
        }
    }
    return found;
}

static int fits(const struct input *block, size_t size)
{
    int has_the_size = size == ANY_SIZE || block->header.kind != INPUT_BYTES || block->header.size == size;
    return size != NO_BLOCK && has_the_size;
}

static void pass_over_removed_blocks(size_t asked_size)
{
    struct input block;
    const unsigned char *at = position, *given = NULL;
    while (at != current->end && (given == NULL || takes_the_last_block)) {
        const unsigned char *next = read_input(at, &block);
        if (block.header.id != ALLOCATION_ID || block.header.kind & OF_THE_HARNESS) {
            break;
        }
        if (fits(&block, asked_size)) {
            given = at;
        } else {
            may_have_other_blocks |= block.header.kind == INPUT_NULL_POINTER || fits(&block, given_size);
        }
        at = next;
    }
    position = given != NULL ? given : at;
    given_size = asked_size;
}

static struct input recorded_input(uint32_t id, size_t size)
{
    struct input found;
    int blocks_may_be_removed = (request.options & BLOCKS_MAY_BE_REMOVED) != 0;
    if (blocks_may_be_removed) {
        pass_over_removed_blocks(id == ALLOCATION_ID && asked_by != OF_THE_HARNESS ? size : NO_BLOCK);
    }
    if (position == current->end) {
        end_run(REPLAY_INPUT_MISSING);
    }
    position = read_input(position, &found);
    if (found.header.id != id || (blocks_may_be_removed && (found.header.kind & OF_THE_HARNESS) != asked_by)) {
        end_run(REPLAY_OTHER_INPUT);
    }
    return found;
}

static struct input next_input(uint32_t id, size_t size)
{
    struct input found = is_copy ? input_like_a_recorded_one(id) : recorded_input(id, size);
    found.header.kind &= ~(uint32_t)OF_THE_HARNESS;
    return found;
}

static uint64_t spelled_constant(uint64_t which)
{
    uint64_t constant;
    copy_bytes(&constant, constants + which % request.constants * sizeof constant, sizeof constant);
    return constant;
}

static uint64_t chosen_integer(uint64_t old, size_t width)
{
    uint64_t value = next_random();
    switch (WAYS[next_random() % sizeof WAYS]) {
    case SMALL:
        return value % ((uint64_t)2 << next_random() % 8);
    case NEAR_THE_OLD:
        return old + value % 5 - 2;
    case TYPE_LIMIT:
        return value % 3 == 0 ? UINT64_MAX : ((uint64_t)1 << (8 * width - 1)) - value % 2;
    case NEAR_A_POWER_OF_TWO:
        return ((uint64_t)1 << (value >> 8) % (8 * width)) + value % 3 - 1;
    case CONSTANT:
        return request.constants != 0 ? spelled_constant(value) : value;
    case COPY:
        return seen_count != 0 ? seen[value % (seen_count < MAX_SEEN ? seen_count : MAX_SEEN)] : value;
    default:
        return value;
    }
}

static uint64_t chosen_float(uint64_t old, size_t width)
{
    uint64_t bits = chosen_integer(old, width);
    uint64_t choice = next_random() % 8;
    double number = (double)(int64_t)bits / (double)(1 << next_random() % 4);
    float narrow = (float)number;
    if (choice < 4) {
        copy_bytes(&bits, width == sizeof narrow ? (void *)&narrow : (void *)&number, width);
    } else if (choice < 5) {
        bits = (bits & (uint64_t)1 << (8 * width - 1)) | (width == sizeof narrow ? 0x7F800000u : 0x7FF0000000000000u);
    }
    return bits;
}

static void change_leaf(unsigned char *target, size_t width, unsigned char kind)
{
    uint64_t value = 0;
    size_t low = width < sizeof value ? width : sizeof value;
    copy_bytes(&value, target, low);
    if (kind == LEAF_FLOAT) {
        value = chosen_float(value, low);
    } else {
        value = chosen_integer(value, low) & (kind == LEAF_BOOL ? 1 : UINT64_MAX);
    }
    copy_bytes(target, &value, low);
    fill_bytes(target + low, value >> 63 ? 0xFF : 0, width - low);
}

static void take_changed_bytes(const struct input *input, unsigned char *target, size_t size)
{
    size_t period = input->header.size;
    size_t end = size < MAX_CHANGED_BYTES ? size : MAX_CHANGED_BYTES;
    size_t width;
    if (period == 0) {
        fill_bytes(target, 0, end);
        return;
    }
    for (size_t at = 0; at < end; at++) {
        target[at] = input->bytes[at % period];
    }
    for (size_t at = 0; at < end; at += width) {
        unsigned char kind = input->shape[at % period];
        uint64_t value = 0;
        for (width = 1; at + width < end && input->shape[(at + width) % period] == LEAF_CONTINUED; width++) {
        }
        if (kind == LEAF_POINTER) {
            continue;
        }
        if (leaf_number++ == changed_leaf || (change_one_in != 0 && next_random() % change_one_in == 0)) {
            change_leaf(target + at, width, kind);
        }
        copy_bytes(&value, target + at, width < sizeof value ? width : sizeof value);
        seen[seen_count++ % MAX_SEEN] = value;
    }
}

static void log_input(const struct input *input, const void *bytes, uint64_t size)
{
    struct input_header header = {input->header.id, (bytes == NULL ? input->header.kind : INPUT_BYTES) | asked_by, size};
    unsigned char *at = shared->log + shared->logged;
    if (size > MAX_LOG_BYTES || 2 * size + sizeof header > MAX_LOG_BYTES - shared->logged) {
        shared->log_is_cut = 1;
        return;
    }
    copy_bytes(at, &header, sizeof header);
    copy_bytes(at + sizeof header, bytes, size);
    for (uint64_t byte = 0; byte < size; byte++) {
        at[sizeof header + size + byte] = input->header.size == 0 ? LEAF_POINTER : input->shape[byte % input->header.size];
    }
    shared->logged += sizeof header + 2 * size;
}

static void take_bytes(struct input input, void *target, size_t size)
{
    if (is_copy) {
        take_changed_bytes(&input, target, size);
    } else if (input.header.kind != INPUT_BYTES) {
        fill_bytes(target, 0, size);
    } else if (input.header.size != size) {
        end_run(REPLAY_OTHER_INPUT);
    } else {
        copy_bytes(target, input.bytes, size);
    }
    log_input(&input, target, size);
}

void leanc_replay_reached(unsigned place)
{
    shared->reached |= (uint64_t)1 << place % 64;
}

static void note(struct numbers *numbers, unsigned place, uint64_t value)
{
    if (numbers->count < MAX_NUMBERS) {
        numbers->list[numbers->count].place = place;
        numbers->list[numbers->count++].value = value;
    }
}

static uint64_t bits_of_a_float(double value)
{
    uint64_t bits = 0;
    if (value != value) {
        bits = NOT_A_NUMBER;
    } else if (value != 0) {
        copy_bytes(&bits, &value, sizeof bits);
    }
    return bits;
}

void lean_c_input(unsigned function, long long value)
{
    note(&shared->inputs, function, (uint64_t)value);
}

void lean_c_float_input(unsigned function, double value)
{
    note(&shared->inputs, function, bits_of_a_float(value));
}

long long lean_c_looked_at(unsigned place, long long value)
{
    note(&shared->looks, place, (uint64_t)value);
    return value;
}

double lean_c_looked_at_float(unsigned place, double value)
{
    note(&shared->looks, place, bits_of_a_float(value));
    return value;
}

void leanc_replay_input(unsigned id, void *target, unsigned long size)
{
    take_bytes(next_input(id, size), target, size);
}

static void *succeeded(void *result)
{
    if (result == NULL) {
        end_run(REPLAY_ALLOCATION_FAILED);
    }
    return result;
}

static int fails(const struct input *input)
{
    int null = input->header.kind == INPUT_NULL_POINTER;
    if (null) {
        log_input(input, NULL, 0);
    }
    return null;
}

void *__wrap_malloc(size_t size)
{
    struct input input = next_input(ALLOCATION_ID, size);
    void *result;
    if (fails(&input)) {
        return NULL;
    }
    filled_an_allocation = is_copy;
    result = succeeded(__real_malloc(size));
    take_bytes(input, result, size);
    return result;
}

static int next_allocation_fails(void)
{
    struct input input = next_input(ALLOCATION_ID, ANY_SIZE);
    input.header.kind = input.header.kind == INPUT_NULL_POINTER ? INPUT_NULL_POINTER : INPUT_UNKNOWN;
    log_input(&input, NULL, 0);
    return input.header.kind == INPUT_NULL_POINTER;
}

void *__wrap_calloc(size_t count, size_t size)
{
    return next_allocation_fails() ? NULL : succeeded(__real_calloc(count, size));
}

void *__wrap_realloc(void *old, size_t size)
{
    return next_allocation_fails() ? NULL : succeeded(__real_realloc(old, size));
}

static void *given_to_the_harness(void *block)
{
    asked_by = 0;
    return block;
}

void *leanc_harness_malloc(size_t size)
{
    asked_by = OF_THE_HARNESS;
    return given_to_the_harness(__wrap_malloc(size));
}

void *leanc_harness_calloc(size_t count, size_t size)
{
    asked_by = OF_THE_HARNESS;
    return given_to_the_harness(__wrap_calloc(count, size));
}

void *leanc_harness_realloc(void *old, size_t size)
{
    asked_by = OF_THE_HARNESS;
    return given_to_the_harness(__wrap_realloc(old, size));
}

static void assume(_Bool holds)
{
    if (!holds) {
        end_run(REPLAY_ASSUMPTION_FAILED);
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
        end_at_a_failed_check("", "", text);
    }
}

void __assert_fail(const char *text, const char *file, unsigned line, const char *function)
{
    char digits[DIGITS];
    (void)function;
    end_at_a_failed_check(file, decimal(line, digits), text);
}

#include "harness_replay_comparisons.h"

static uint64_t clock_ms(long clock)
{
    struct timespec now;
    now.tv_sec = now.tv_nsec = 0;
    kernel(SYS_clock_gettime, clock, (long)&now, 0, 0);
    return (uint64_t)now.tv_sec * MS_PER_S + (uint64_t)now.tv_nsec / NS_PER_MS;
}

static uint64_t cpu_time_of(long run)
{
    return clock_ms(~run * (1 << CPU_CLOCK_BITS) + CPU_CLOCK_OF_A_PROCESS);
}

static uint64_t cpu_time_of_the_ended_runs(void)
{
    struct rusage used;
    kernel(SYS_getrusage, RUSAGE_CHILDREN, (long)&used, 0, 0);
    return (uint64_t)(used.ru_utime.tv_sec + used.ru_stime.tv_sec) * MS_PER_S
        + (uint64_t)(used.ru_utime.tv_usec + used.ru_stime.tv_usec) / US_PER_MS;
}

static uint64_t smaller(uint64_t one, uint64_t other)
{
    return one < other ? one : other;
}

static int over_the_time_limit(long run, uint64_t cpu_ms, uint64_t until)
{
    return cpu_time_of(run) >= cpu_ms || clock_ms(CLOCK_MONOTONIC) >= until;
}

static int over_the_memory_limit(long run)
{
    char digits[DIGITS];
    char text[128];
    unsigned long resident_pages = 0;
    const char *at = text;
    long statm;
    append(append(append(text, "/proc/"), decimal((unsigned long)run, digits)), "/statm");
    statm = kernel(SYS_open, (long)text, O_RDONLY | O_CLOEXEC, 0, 0);
    if (statm < 0) {
        return 0;
    }
    fill_bytes(text, 0, sizeof text);
    kernel(SYS_read, statm, (long)text, sizeof text - 1, 0);
    kernel(SYS_close, statm, 0, 0, 0);
    while (*at != 0 && *at++ != ' ') {
    }
    for (; *at >= '0' && *at <= '9'; at++) {
        resident_pages = resident_pages * 10 + (unsigned long)(*at - '0');
    }
    return resident_pages / PAGES_PER_MB > request.memory_mb;
}

static void move_the_heap(void)
{
    for (size_t size = 1; size < LARGEST_MOVED; size += size / 8 + 1) {
        for (uint32_t moved = 0; moved < request.place; moved++) {
            (void)__real_malloc(size);
        }
    }
}

static void leave_other_bytes_on_the_stack(void)
{
    unsigned char left[LEFT_ON_THE_STACK];
    fill_bytes(left, (unsigned char)request.place, sizeof left);
}

static void run_main(void)
{
    static char name[] = "harness";
    static char *arguments[] = {name, NULL};
    (void)__real_main(1, arguments, arguments + 1);
}

static void run_at_another_place(void)
{
    unsigned char moved[STEP_ON_THE_STACK * request.place];
    fill_bytes(moved, 0, sizeof moved);
    move_the_heap();
    leave_other_bytes_on_the_stack();
    run_main();
}

static _Noreturn void run_the_program(const struct path *path)
{
    kernel(SYS_prctl, PR_SET_PDEATHSIG, SIGKILL, 0, 0);
    if (kernel(SYS_dup2, nowhere, STDOUT_FILENO, 0, 0) < 0 || kernel(SYS_dup2, nowhere, STDERR_FILENO, 0, 0) < 0) {
        end_run(REPLAY_NO_RESULT);
    }
    kernel(SYS_rt_sigprocmask, SIG_UNBLOCK, (long)&END_OF_A_RUN, 0, sizeof END_OF_A_RUN);
    __sanitizer_set_report_fd((void *)(intptr_t)report_fd);
    __sanitizer_set_death_callback(end_at_a_sanitizer_death);
    current = path;
    position = path->start;
    given_size = NO_BLOCK;
    reports_left = learns ? MAX_REPORTS : 0;
    if (request.place == 0) {
        run_main();
    } else {
        run_at_another_place();
    }
    if (request.options & BLOCKS_MAY_BE_REMOVED) {
        pass_over_removed_blocks(NO_BLOCK);
    }
    if (!is_copy && position != path->end) {
        end_run(REPLAY_INPUT_LEFT);
    }
    end_run(may_have_other_blocks ? REPLAY_OTHER_BLOCKS : REPLAY_FINISHED);
}

static int is_a_fault(int number)
{
    static const int FAULTS[] = {SIGABRT, SIGBUS, SIGFPE, SIGILL, SIGSEGV, SIGSYS, SIGTRAP};
    size_t at = 0;
    while (at < sizeof FAULTS / sizeof *FAULTS && FAULTS[at] != number) {
        at++;
    }
    return at < sizeof FAULTS / sizeof *FAULTS;
}

static int ended_with_a_failure(int status)
{
    int ended_itself = WIFEXITED(status) && WEXITSTATUS(status) != shared->ended_with;
    int failed = WIFSIGNALED(status) ? is_a_fault(WTERMSIG(status)) : ended_itself && WEXITSTATUS(status) != 0;
    if (failed) {
        char digits[DIGITS];
        put(report_fd, WIFSIGNALED(status) ? "LEANC-REPLAY-ENDED signal " : "LEANC-REPLAY-ENDED exit status ");
        put(report_fd, decimal((unsigned long)(WIFSIGNALED(status) ? WTERMSIG(status) : WEXITSTATUS(status)), digits));
        put(report_fd, "\n");
    }
    return failed;
}

static int replayed(const struct path *path, uint64_t end)
{
    const struct timespec poll = {0, POLL_NS};
    uint64_t started = clock_ms(CLOCK_MONOTONIC);
    uint64_t until = smaller(started + WALL_TIME_PER_CPU_TIME * (uint64_t)request.run_ms, end);
    uint64_t used_ms = cpu_time_of_the_ended_runs();
    int status = SIGKILL;
    int cut_short = 0;
    long run;
    if (started >= end || used_ms >= request.total_ms) {
        return REPLAY_NOT_STARTED;
    }
    shared->ended_with = NOT_ENDED_HERE;
    shared->logged = 0;
    shared->inputs.count = 0;
    shared->looks.count = 0;
    shared->log_is_cut = 0;
    recorded->count = 0;
    recorded->is_long = 0;
    recorded->run++;
    kernel(SYS_lseek, report_fd, 0, SEEK_SET, 0);
    run = kernel(SYS_fork, 0, 0, 0, 0);
    if (run == 0) {
        run_the_program(path);
    }
    while (run > 0 && kernel(SYS_wait4, run, (long)&status, WNOHANG, 0) == 0) {
        int waited_in_vain = kernel(SYS_rt_sigtimedwait, (long)&END_OF_A_RUN, 0, (long)&poll, sizeof END_OF_A_RUN) < 0;
        if (waited_in_vain && (over_the_time_limit(run, smaller(request.run_ms, request.total_ms - used_ms), until) || over_the_memory_limit(run))) {
            kernel(SYS_kill, run, SIGKILL, 0, 0);
            cut_short = 1;
        }
    }
    runs_cut_short += cut_short;
    if (shared->contradicted || ended_with_a_failure(status)) {
        return REPLAY_CONTRADICTION;
    }
    return WIFEXITED(status) && WEXITSTATUS(status) == shared->ended_with ? shared->ended_with : REPLAY_NO_RESULT;
}

static void write_down(const struct numbers *numbers)
{
    char digits[DIGITS];
    for (uint32_t at = 0; at < numbers->count && at < MAX_NUMBERS; at++) {
        char *end = append(append(kept_runs + kept_length, " "), decimal(numbers->list[at].place, digits));
        kept_length = (size_t)(append(append(end, ":"), decimal(numbers->list[at].value, digits)) - kept_runs);
    }
}

static void write_down_the_run(void)
{
    size_t most_text = MOST_TEXT_OF_THE_NUMBERS + 2 * shared->logged;
    if (!(request.options & KEEPS_RUNS) || shared->log_is_cut || kept_length + most_text > MAX_KEPT_TEXT) {
        return;
    }
    kept_length = (size_t)(append(kept_runs + kept_length, is_copy ? "\nc" : "\n") - kept_runs);
    write_down(&shared->inputs);
    kept_length = (size_t)(append(kept_runs + kept_length, ";") - kept_runs);
    write_down(&shared->looks);
    kept_length = (size_t)(append_hex(append(kept_runs + kept_length, ";"), shared->log, shared->logged) - kept_runs);
}

static void show_the_contradiction(void)
{
    static char report[1 << 16];
    static char values[2 * MAX_SHOWN_BYTES + 1];
    size_t shown = shared->logged < MAX_SHOWN_BYTES ? shared->logged : MAX_SHOWN_BYTES;
    long length = kernel(SYS_lseek, report_fd, 0, SEEK_CUR, 0);
    (void)append_hex(values, shared->log, shown);
    put(STDOUT_FILENO, "\n");
    put(STDOUT_FILENO, values);
    kernel(SYS_lseek, report_fd, 0, SEEK_SET, 0);
    kernel(SYS_read, report_fd, (long)report, length < (long)sizeof report ? length : (long)sizeof report - 1, 0);
    put(STDERR_FILENO, report);
}

static void show_the_ending(int code, int follows_a_comparison)
{
    char digits[DIGITS];
    put(STDOUT_FILENO, decimal((unsigned long)code, digits));
    put(STDOUT_FILENO, follows_a_comparison ? "c " : " ");
}

static int read_request(void)
{
    size_t length = 0;
    long count;
    const unsigned char *at = request_bytes + sizeof request;
    const unsigned char *data;
    while ((count = kernel(SYS_read, STDIN_FILENO, (long)(request_bytes + length), (long)(sizeof request_bytes - length), 0)) > 0) {
        length += (size_t)count;
    }
    copy_bytes(&request, request_bytes, sizeof request);
    if (length == sizeof request_bytes || request.paths > MAX_PATHS) {
        return 0;
    }
    constants = at + request.paths * sizeof(uint64_t);
    data = constants + request.constants * sizeof(uint64_t);
    for (uint32_t number = 0; number < request.paths; number++) {
        struct input input;
        uint64_t size;
        copy_bytes(&size, at + number * sizeof size, sizeof size);
        paths[number] = (struct path){data, data + size, 0};
        for (const unsigned char *next = data; next < data + size;) {
            next = read_input(next, &input);
            for (uint64_t byte = 0; byte < input.header.size; byte++) {
                paths[number].leaves += input.shape[byte] != LEAF_CONTINUED && input.shape[byte] != LEAF_POINTER;
            }
        }
        data += size;
    }
    return data == request_bytes + length;
}

static int can_be_changed(int code)
{
    return code == REPLAY_FINISHED || code == REPLAY_INPUT_MISSING || code == REPLAY_INPUT_LEFT || code == REPLAY_OTHER_INPUT;
}

static void choose_the_bases(void)
{
    for (int every_path = 0; every_path < 2 && base_count == 0; every_path++) {
        for (uint32_t number = 0; number < request.paths; number++) {
            int stopped = every_path && codes[number] == REPLAY_ASSUMPTION_FAILED;
            if (paths[number].leaves != 0 && (stopped || can_be_changed(codes[number]))) {
                bases[base_count++] = &paths[number];
            }
        }
    }
}

static const struct path *choose_at_random(void)
{
    static const uint64_t ONE_IN[] = {1, 0, 2, 4};
    static uint32_t copies;
    const struct path *path = bases[copies % base_count];
    random_state = request.seed ^ copies;
    random_state = next_random();
    change_one_in = ONE_IN[copies / base_count % (sizeof ONE_IN / sizeof *ONE_IN)];
    changed_leaf = next_random() % path->leaves;
    copies++;
    return path;
}

static void *shared_memory(size_t size)
{
    long memory = kernel(SYS_mmap, 0, (long)size, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS);
    return memory > 0 ? (void *)memory : NULL;
}

static int prepared(void)
{
    nowhere = (int)kernel(SYS_open, (long)"/dev/null", O_WRONLY | O_CLOEXEC, 0, 0);
    report_fd = (int)kernel(SYS_memfd_create, (long)"report", MFD_CLOEXEC, 0, 0);
    shared = shared_memory(sizeof *shared);
    recorded = shared_memory(sizeof *recorded);
    kernel(SYS_rt_sigprocmask, SIG_BLOCK, (long)&END_OF_A_RUN, 0, sizeof END_OF_A_RUN);
    return nowhere >= 0 && report_fd >= 0 && shared != NULL && recorded != NULL && read_request();
}

static int replayed_path(const struct path *path, uint64_t end)
{
    int code = replayed(path, end);
    if (request.options & BLOCKS_MAY_BE_REMOVED && code != REPLAY_FINISHED && code != REPLAY_CONTRADICTION) {
        takes_the_last_block = 1;
        code = replayed(path, end) == REPLAY_CONTRADICTION ? REPLAY_CONTRADICTION : code;
        takes_the_last_block = 0;
    }
    show_the_ending(code, 0);
    if (code == REPLAY_FINISHED) {
        write_down_the_run();
    }
    if (code != REPLAY_NOT_STARTED) {
        learn_from_the_run(code, NULL);
    }
    return code;
}

static int replayed_copy(const struct choice *choice, uint64_t end)
{
    const struct path *path;
    int code;
    if (choice == NULL) {
        path = choose_at_random();
    } else {
        path = &parent->path;
        changed_leaf = UINT64_MAX;
        change_one_in = 0;
        change(choice);
    }
    code = runs_cut_short < MAX_RUNS_CUT_SHORT ? replayed(path, end) : REPLAY_NOT_STARTED;
    show_the_ending(code, choice != NULL && code != REPLAY_NOT_STARTED);
    if (code == REPLAY_FINISHED) {
        write_down_the_run();
    }
    if (choice != NULL) {
        change(choice);
    }
    if (!learns || code == REPLAY_NOT_STARTED) {
        return code;
    }
    learn_from_the_run(code, choice);
    if (choice != NULL && probe != NO_PROBE) {
        learn_from_the_probe();
    }
    return code;
}

int __wrap_main(void)
{
    char digits[DIGITS];
    int code = REPLAY_FINISHED;
    uint64_t end;
    if (!prepared()) {
        end_process(REPLAY_NO_RESULT);
    }
    end = clock_ms(CLOCK_MONOTONIC) + WALL_TIME_PER_CPU_TIME * (uint64_t)request.total_ms;
    for (uint32_t number = 0; number < request.paths && (code != REPLAY_CONTRADICTION || request.options & REPLAYS_EVERY_PATH); number++) {
        shared->contradicted = 0;
        code = codes[number] = replayed_path(&paths[number], end);
    }
    choose_the_bases();
    is_copy = 1;
    for (uint32_t copy = 0; base_count != 0 && copy < request.copies && code != REPLAY_CONTRADICTION; copy++) {
        learns = copy >= COPIES_AT_RANDOM;
        code = replayed_copy(learns ? next_choice() : NULL, end);
    }
    if (code == REPLAY_CONTRADICTION) {
        show_the_contradiction();
    } else {
        put(STDOUT_FILENO, kept_runs);
        put(STDOUT_FILENO, "\n=");
        put(STDOUT_FILENO, decimal(shared->reached, digits));
    }
    end_process(code == REPLAY_CONTRADICTION ? REPLAY_CONTRADICTION : REPLAY_FINISHED);
}
