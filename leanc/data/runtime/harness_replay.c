#define _GNU_SOURCE

#include <fcntl.h>
#include <sanitizer/common_interface_defs.h>
#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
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
    REPLAY_NOT_STARTED = 68
};
enum input_kind { INPUT_BYTES = 0, INPUT_UNKNOWN = 1, INPUT_NULL_POINTER = 2 };
enum leaf_kind { LEAF_BOOL = 'b', LEAF_FLOAT = 'f', LEAF_POINTER = 'p', LEAF_CONTINUED = '.' };
enum { ALLOCATION_ID = 0, MAX_PATHS = 32, MAX_IDS = 4096, MAX_SEEN = 64, MAX_RUNS_CUT_SHORT = 3 };
enum { MAX_REQUEST_BYTES = 32 << 20, MAX_LOG_BYTES = 1 << 20, MAX_SHOWN_BYTES = 4096, MAX_CHANGED_BYTES = 1 << 16 };
enum { POLL_NS = 20 * 1000 * 1000, MS_PER_S = 1000, NS_PER_MS = 1000 * 1000 };

enum way { SMALL, NEGATIVE, NEAR_THE_OLD, TYPE_LIMIT, NEAR_A_POWER_OF_TWO, CONSTANT, NEAR_A_CONSTANT, COPY, RANDOM };

static const unsigned char WAYS[] = {
    SMALL, SMALL, SMALL, NEGATIVE, NEAR_THE_OLD, NEAR_THE_OLD, TYPE_LIMIT, NEAR_A_POWER_OF_TWO,
    CONSTANT, CONSTANT, CONSTANT, CONSTANT, NEAR_A_CONSTANT, COPY, RANDOM, RANDOM
};
static const char FAILED_CHECK_MARKER[] = "LEANC-REPLAY-FAILED";

struct request {
    uint64_t seed;
    uint32_t paths;
    uint32_t copies;
    uint32_t constants;
    uint32_t memory_mb;
    uint32_t run_ms;
    uint32_t total_ms;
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
struct shared_with_the_run {
    int contradicted;
    int ended_with;
    size_t logged;
    unsigned char log[MAX_LOG_BYTES];
};

void *__real_malloc(size_t size);
void *__real_calloc(size_t count, size_t size);
void *__real_realloc(void *old, size_t size);
int __real_main(void);

static _Alignas(8) unsigned char request_bytes[MAX_REQUEST_BYTES];
static struct request request;
static struct path paths[MAX_PATHS];
static const unsigned char *constants;
static struct shared_with_the_run *shared;
static int report_fd;
static int nowhere;
static int runs_cut_short;
static sigset_t end_of_a_run;

static const struct path *current;
static const unsigned char *position;

static int is_copy;
static uint64_t random_state;
static uint64_t changed_leaf;
static uint64_t change_one_in;
static uint64_t leaf_number;
static uint32_t asked[MAX_IDS];
static uint64_t seen[MAX_SEEN];
static uint64_t seen_count;

static _Noreturn void end_run(int code)
{
    shared->ended_with = code;
    _exit(code);
}

void __asan_on_error(void)
{
    shared->contradicted = 1;
}

void __ubsan_on_report(void)
{
    shared->contradicted = 1;
}

static void end_at_a_sanitizer_death(void)
{
    end_run(REPLAY_NO_RESULT);
}

static _Noreturn void end_at_a_failed_check(const char *file, const char *line, const char *text)
{
    shared->contradicted = 1;
    dprintf(report_fd, "%s %s:%s:%s\n", FAILED_CHECK_MARKER, file, line, text);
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
    memcpy(&found->header, at, sizeof found->header);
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

static struct input input_like_a_recorded_one(uint32_t id)
{
    struct input found = {{id, INPUT_UNKNOWN, 0}, NULL, NULL};
    uint32_t number = id < MAX_IDS ? asked[id]++ : 0;
    if (!find_input(current, id, number, &found)) {
        for (uint32_t other = 0; other < request.paths && !find_input(&paths[other], id, number, &found); other++) {
        }
    }
    return found;
}

static struct input next_input(uint32_t id)
{
    struct input found;
    if (is_copy) {
        return input_like_a_recorded_one(id);
    }
    if (position == current->end) {
        end_run(REPLAY_INPUT_MISSING);
    }
    position = read_input(position, &found);
    if (found.header.id != id) {
        end_run(REPLAY_OTHER_INPUT);
    }
    return found;
}

static uint64_t spelled_constant(uint64_t which)
{
    uint64_t constant;
    memcpy(&constant, constants + which % request.constants * sizeof constant, sizeof constant);
    return constant;
}

static uint64_t chosen_integer(uint64_t old, size_t width)
{
    uint64_t value = next_random();
    uint64_t small = value % ((uint64_t)2 << next_random() % 8);
    uint64_t step = value % 3 - 1;
    switch (WAYS[next_random() % sizeof WAYS]) {
    case SMALL:
        return small;
    case NEGATIVE:
        return 0 - small;
    case NEAR_THE_OLD:
        return old + value % 5 - 2;
    case TYPE_LIMIT:
        return value % 3 == 0 ? UINT64_MAX : ((uint64_t)1 << (8 * width - 1)) - value % 2;
    case NEAR_A_POWER_OF_TWO:
        return ((uint64_t)1 << (value >> 8) % (8 * width)) + step;
    case CONSTANT:
        return request.constants != 0 ? spelled_constant(value >> 8) : value;
    case NEAR_A_CONSTANT:
        return request.constants != 0 ? spelled_constant(value >> 8) + step : value;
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
        memcpy(&bits, width == sizeof narrow ? (void *)&narrow : (void *)&number, width);
    } else if (choice < 5) {
        bits = (bits & (uint64_t)1 << (8 * width - 1)) | (width == sizeof narrow ? 0x7F800000u : 0x7FF0000000000000u);
    }
    return bits;
}

static void change_leaf(unsigned char *target, size_t width, unsigned char kind)
{
    uint64_t value = 0;
    size_t low = width < sizeof value ? width : sizeof value;
    memcpy(&value, target, low);
    if (kind == LEAF_FLOAT) {
        value = chosen_float(value, low);
    } else {
        value = chosen_integer(value, low) & (kind == LEAF_BOOL ? 1 : UINT64_MAX);
    }
    memcpy(target, &value, low);
    memset(target + low, value >> 63 ? 0xFF : 0, width - low);
}

static void take_changed_bytes(const struct input *input, unsigned char *target, size_t size)
{
    size_t period = input->header.size;
    size_t end = size < MAX_CHANGED_BYTES ? size : MAX_CHANGED_BYTES;
    size_t width;
    if (input->header.kind != INPUT_BYTES || period == 0) {
        memset(target, 0, end);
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
        memcpy(&value, target + at, width < sizeof value ? width : sizeof value);
        seen[seen_count++ % MAX_SEEN] = value;
    }
}

static void log_input(uint32_t id, const void *bytes, uint64_t size)
{
    struct input_header header = {id, INPUT_BYTES, size};
    if (size + sizeof header > MAX_LOG_BYTES - shared->logged) {
        return;
    }
    memcpy(shared->log + shared->logged, &header, sizeof header);
    memcpy(shared->log + shared->logged + sizeof header, bytes, size);
    shared->logged += sizeof header + size;
}

static void take_bytes(struct input input, void *target, size_t size)
{
    if (is_copy) {
        take_changed_bytes(&input, target, size);
    } else if (input.header.kind != INPUT_BYTES) {
        memset(target, 0, size);
    } else if (input.header.size != size) {
        end_run(REPLAY_OTHER_INPUT);
    } else {
        memcpy(target, input.bytes, size);
    }
    log_input(input.header.id, target, size);
}

void leanc_replay_input(unsigned id, void *target, unsigned long size)
{
    take_bytes(next_input(id), target, size);
}

static void *succeeded(void *result)
{
    if (result == NULL) {
        end_run(REPLAY_ALLOCATION_FAILED);
    }
    return result;
}

void *__wrap_malloc(size_t size)
{
    struct input input = next_input(ALLOCATION_ID);
    void *result;
    if (input.header.kind == INPUT_NULL_POINTER) {
        return NULL;
    }
    result = succeeded(__real_malloc(size));
    take_bytes(input, result, size);
    return result;
}

void *__wrap_calloc(size_t count, size_t size)
{
    return next_input(ALLOCATION_ID).header.kind == INPUT_NULL_POINTER ? NULL : succeeded(__real_calloc(count, size));
}

void *__wrap_realloc(void *old, size_t size)
{
    return next_input(ALLOCATION_ID).header.kind == INPUT_NULL_POINTER ? NULL : succeeded(__real_realloc(old, size));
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
    char number[16];
    (void)function;
    snprintf(number, sizeof number, "%u", line);
    end_at_a_failed_check(file, number, text);
}

static uint64_t now_ms(void)
{
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return (uint64_t)now.tv_sec * MS_PER_S + (uint64_t)now.tv_nsec / NS_PER_MS;
}

static int over_the_memory_limit(pid_t run)
{
    char text[128];
    ssize_t length;
    unsigned long resident = 0;
    int statm;
    snprintf(text, sizeof text, "/proc/%ld/statm", (long)run);
    statm = open(text, O_RDONLY | O_CLOEXEC);
    if (statm < 0) {
        return 0;
    }
    length = read(statm, text, sizeof text - 1);
    close(statm);
    text[length < 0 ? 0 : length] = 0;
    return sscanf(text, "%*lu %lu", &resident) == 1 && resident * (unsigned long)sysconf(_SC_PAGESIZE) >> 20 > request.memory_mb;
}

static _Noreturn void run_the_program(const struct path *path)
{
    if (dup2(nowhere, STDOUT_FILENO) < 0 || dup2(nowhere, STDERR_FILENO) < 0) {
        end_run(REPLAY_NO_RESULT);
    }
    sigprocmask(SIG_UNBLOCK, &end_of_a_run, NULL);
    __sanitizer_set_report_fd((void *)(intptr_t)report_fd);
    __sanitizer_set_death_callback(end_at_a_sanitizer_death);
    current = path;
    position = path->start;
    (void)__real_main();
    end_run(is_copy || position == path->end ? REPLAY_FINISHED : REPLAY_INPUT_LEFT);
}

static int replayed(const struct path *path, uint64_t end)
{
    const struct timespec poll = {0, POLL_NS};
    uint64_t started = now_ms();
    uint64_t until = started + request.run_ms < end ? started + request.run_ms : end;
    int status = SIGKILL;
    int cut_short = 0;
    pid_t run;
    if (started >= end) {
        return REPLAY_NOT_STARTED;
    }
    shared->ended_with = REPLAY_NO_RESULT;
    shared->logged = 0;
    if (ftruncate(report_fd, 0) != 0 || lseek(report_fd, 0, SEEK_SET) != 0) {
        return REPLAY_NO_RESULT;
    }
    run = _Fork();
    if (run == 0) {
        run_the_program(path);
    }
    while (run > 0 && waitpid(run, &status, WNOHANG) == 0) {
        if (sigtimedwait(&end_of_a_run, NULL, &poll) < 0 && (now_ms() >= until || over_the_memory_limit(run))) {
            kill(run, SIGKILL);
            cut_short = 1;
        }
    }
    runs_cut_short += cut_short;
    if (shared->contradicted) {
        return REPLAY_CONTRADICTION;
    }
    return WIFEXITED(status) && WEXITSTATUS(status) == shared->ended_with ? shared->ended_with : REPLAY_NO_RESULT;
}

static void show_the_contradiction(void)
{
    char report[1 << 16];
    ssize_t length = pread(report_fd, report, sizeof report, 0);
    size_t shown = shared->logged < MAX_SHOWN_BYTES ? shared->logged : MAX_SHOWN_BYTES;
    printf("\n");
    for (size_t at = 0; at < shown; at++) {
        printf("%02x", shared->log[at]);
    }
    fflush(stdout);
    if (length > 0) {
        (void)!write(STDERR_FILENO, report, (size_t)length);
    }
}

static int read_request(void)
{
    size_t length = 0;
    ssize_t count;
    const unsigned char *at = request_bytes + sizeof request;
    const unsigned char *data;
    while (length < sizeof request_bytes && (count = read(STDIN_FILENO, request_bytes + length, sizeof request_bytes - length)) > 0) {
        length += (size_t)count;
    }
    memcpy(&request, request_bytes, sizeof request);
    if (length == sizeof request_bytes || request.paths > MAX_PATHS) {
        return 0;
    }
    constants = at + request.paths * sizeof(uint64_t);
    data = constants + request.constants * sizeof(uint64_t);
    for (uint32_t number = 0; number < request.paths; number++) {
        struct input input;
        uint64_t size;
        memcpy(&size, at + number * sizeof size, sizeof size);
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

static int can_be_changed(const struct path *path, int code)
{
    int other_inputs = code == REPLAY_INPUT_MISSING || code == REPLAY_INPUT_LEFT || code == REPLAY_OTHER_INPUT;
    return path->leaves != 0 && (code == REPLAY_FINISHED || other_inputs);
}

static void choose_changes(uint32_t copy, uint32_t round, const struct path *path)
{
    static const uint64_t ONE_IN[] = {1, 0, 2, 4};
    is_copy = 1;
    random_state = request.seed ^ copy;
    random_state = next_random();
    change_one_in = ONE_IN[round % (sizeof ONE_IN / sizeof *ONE_IN)];
    changed_leaf = next_random() % path->leaves;
}

static int prepared(void)
{
    nowhere = open("/dev/null", O_WRONLY | O_CLOEXEC);
    report_fd = memfd_create("report", MFD_CLOEXEC);
    shared = mmap(NULL, sizeof *shared, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
    sigemptyset(&end_of_a_run);
    sigaddset(&end_of_a_run, SIGCHLD);
    return nowhere >= 0 && report_fd >= 0 && shared != MAP_FAILED && sigprocmask(SIG_BLOCK, &end_of_a_run, NULL) == 0 && read_request();
}

int __wrap_main(void)
{
    const struct path *bases[MAX_PATHS];
    uint32_t base_count = 0;
    int code = REPLAY_FINISHED;
    uint64_t end;
    if (!prepared()) {
        _exit(REPLAY_NO_RESULT);
    }
    end = now_ms() + request.total_ms;
    for (uint32_t number = 0; number < request.paths && code != REPLAY_CONTRADICTION; number++) {
        code = replayed(&paths[number], end);
        printf("%d ", code);
        if (can_be_changed(&paths[number], code)) {
            bases[base_count++] = &paths[number];
        }
    }
    for (uint32_t copy = 0; base_count != 0 && copy < request.copies && code != REPLAY_CONTRADICTION; copy++) {
        const struct path *base = bases[copy % base_count];
        choose_changes(copy, copy / base_count, base);
        code = runs_cut_short < MAX_RUNS_CUT_SHORT ? replayed(base, end) : REPLAY_NOT_STARTED;
        printf("%d ", code);
    }
    if (code == REPLAY_CONTRADICTION) {
        show_the_contradiction();
    }
    fflush(stdout);
    _exit(code == REPLAY_CONTRADICTION ? REPLAY_CONTRADICTION : REPLAY_FINISHED);
}
