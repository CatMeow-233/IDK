#include <fcntl.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/time.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

enum { RETURNED = 40, NOT_ALLOWED, UNDECIDED, DISAGREES };
enum { INPUTS = 1000, MOST_BLOCKS = 256, MOST_ELEMENTS = 4096, MOST_TEXT = 400, MOST_CLAUSES = 64, MOST_CUT_SHORT = 20 };
enum { CPU_TIME_OF_A_CALL_US = 100000, TIME_OF_A_CALL_S = 1, TIME_OF_ALL_CALLS_S = 20 };

extern const uint64_t leanc_integers[];
extern const size_t leanc_integer_count;
extern const double leanc_reals[];
extern const size_t leanc_real_count;

static struct {
    const char *evaluated[MOST_CLAUSES + 1], *broken[MOST_CLAUSES + 1];
    int is_inside;
    char text[MOST_TEXT];
} *shared;
static struct block {
    const char *type;
    char *start;
    size_t count;
} blocks[MOST_BLOCKS];
static size_t block_count, last_count;
static uint64_t random_state, last_value;
static int is_tame, open_calls, disagrees;

static uint64_t next_random(void)
{
    uint64_t mixed = random_state += 0x9E3779B97F4A7C15u;
    mixed = (mixed ^ mixed >> 30) * 0xBF58476D1CE4E5B9u;
    mixed = (mixed ^ mixed >> 27) * 0x94D049BB133111EBu;
    return mixed ^ mixed >> 31;
}

static uint64_t below(uint64_t bound) { return next_random() % bound; }

static void note(const char *format, ...)
{
    size_t used = strlen(shared->text);
    va_list values;
    va_start(values, format);
    vsnprintf(shared->text + used, MOST_TEXT - used, format, values);
    va_end(values);
}

static void note_name(const char *name) { note("%s%s =", *shared->text ? ", " : "", name); }

static uint64_t some_integer(size_t size)
{
    switch (below(is_tame ? 10 : 16)) {
    case 0: case 1: case 2: case 3: return below(4);
    case 4: case 5: return below(17);
    case 6: return last_count - 1 + below(3);
    case 7: return last_value;
    case 8: case 9: case 10: return (below(4) ? 1 : (uint64_t)-1) * leanc_integers[below(leanc_integer_count)] - 1 + below(3);
    case 11: return 0 - below(17);
    case 12: case 13: return ((uint64_t)1 << (8 * (size < 8 ? size : 8) - 1 - below(2) * below(8))) - 1 + below(3);
    case 14: return below(1000);
    default: return next_random();
    }
}

static double some_real(void)
{
    switch (below(is_tame ? 6 : 8)) {
    case 0: case 1: return (double)below(17);
    case 2: return (double)below(200) / 10 - 10;
    case 3: case 4: case 5: return (below(4) ? 1 : -1) * leanc_reals[below(leanc_real_count)];
    case 6: return (double)(int64_t)next_random();
    default: return (double)next_random() / ((double)next_random() + 1);
    }
}

void leanc_fill_reals(const char *name, void *to, size_t size, size_t count, int is_unsigned, int bits)
{
    (void)is_unsigned, (void)bits;
    note_name(name);
    for (size_t i = 0; i < count; i++) {
        double value = some_real();
        if (size == sizeof(float)) value = ((float *)to)[i] = (float)value;
        else if (size == sizeof(double)) ((double *)to)[i] = value;
        else ((long double *)to)[i] = value;
        note(" %.17g", value);
    }
}

void leanc_fill_integers(const char *name, void *to, size_t size, size_t count, int is_unsigned, int bits)
{
    int ascends = below(4) == 0, ends_with_zero = count > 1 && below(2);
    unsigned unused = 64 - (unsigned)(bits < 64 ? bits : size < 8 ? 8 * (int)size : 64);
    note_name(name);
    for (size_t i = 0; i < count; i++) {
        last_value = ascends && i ? last_value + below(3) : some_integer(size);
        if (ends_with_zero && i + 1 == count) last_value = 0;
        if (bits < 64) last_value &= ((uint64_t)1 << bits) - 1;
        memcpy((char *)to + i * size, &last_value, size < 8 ? size : 8);
        if (is_unsigned) note(" %llu", (unsigned long long)(last_value << unused >> unused));
        else note(" %lld", (long long)((int64_t)(last_value << unused) >> unused));
    }
}

void *leanc_block(const char *name, const char *type, size_t size, size_t *count)
{
    size_t length = is_tame || below(4) ? 1 + below(1 + below(12)) : leanc_integers[below(leanc_integer_count)] + below(2);
    size_t known = block_count && below(4) == 0 ? below(block_count) : MOST_BLOCKS;
    *count = 0;
    note_name(name);
    if (known < MOST_BLOCKS && strcmp(blocks[known].type, type) == 0) {
        size_t offset = below(blocks[known].count + 1);
        note(" block %zu + %zu", known, offset);
        return blocks[known].start + offset * size;
    }
    if (length == 0 || length > MOST_ELEMENTS) length = 1;
    char *start = below(16) && block_count < MOST_BLOCKS ? calloc(length, size) : NULL;
    if (start == NULL) {
        note(" NULL");
        return NULL;
    }
    note(" block %zu of %zu", block_count, length);
    blocks[block_count++] = (struct block){type, start, length};
    last_count = *count = length;
    return start;
}

#ifdef E_ACSL_SEGMENT_MMODEL
#include "e_acsl_clauses.h"

int LEANC_TARGET(void);

__attribute__((no_instrument_function)) void __cyg_profile_func_enter(void *function, void *place)
{
    (void)place;
    if (function != (void *)LEANC_TARGET || shared == NULL) return;
    shared->is_inside = 1;
    open_calls++;
}

__attribute__((no_instrument_function)) void __cyg_profile_func_exit(void *function, void *place)
{
    (void)place;
    open_calls -= function == (void *)LEANC_TARGET;
}

static int is_new(const char *clause, const char **known)
{
    int i = 0;
    while (i < MOST_CLAUSES && known[i] != NULL && known[i] != clause) i++;
    if (i == MOST_CLAUSES || known[i] == clause) return 0;
    known[i] = clause;
    return 1;
}

void __e_acsl_assert(int holds, __e_acsl_assert_data_t *data)
{
    static int undefined_lines[MOST_CLAUSES], undefined_count;
    int i = 0, is_known = __e_acsl_sound_verdict && undefined_count < MOST_CLAUSES && !is_misread_by_e_acsl(data->pred_txt);
    int is_a_promise = open_calls == 0 && strcmp(data->kind, "Postcondition") == 0;
    if (strcmp(data->kind, "RTE") == 0) {
        if (!holds && is_known) undefined_lines[undefined_count++] = data->line;
        return;
    }
    while (i < undefined_count) is_known &= undefined_lines[i++] != data->line;
    if (!shared->is_inside && !(is_known && holds)) _exit(is_known ? NOT_ALLOWED : UNDECIDED);
    if (!is_known) return;
    if (is_a_promise) is_new(data->pred_txt, shared->evaluated);
    if (holds) return;
    if (is_new(data->pred_txt, shared->broken)) {
        dprintf(STDERR_FILENO, "\n" LEANC_MARKER " broken %s:%d ", data->file, data->line);
        for (const char *c = data->pred_txt; *c; c++) dprintf(STDERR_FILENO, "%c", *c == '\n' ? ' ' : *c);
        dprintf(STDERR_FILENO, "\n" LEANC_MARKER " input %s\n", shared->text);
    }
    disagrees = 1;
    if (!is_a_promise) _exit(DISAGREES);
}
#endif

int leanc_next_input(int count, char **arguments)
{
    static char allowed[INPUTS + 1];
    const char *chosen = count > 1 ? arguments[1] : NULL;
    int ended = 0, not_allowed = 0, undecided = 0, cut_short = 0, evaluated = 0, status;
    time_t end = time(NULL) + TIME_OF_ALL_CALLS_S;
    shared = mmap(NULL, sizeof *shared, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
    for (int index = 0; index < INPUTS && cut_short < MOST_CUT_SHORT && time(NULL) < end; index++) {
        allowed[index] = '-';
        if (chosen != NULL && chosen[index] == 0) break;
        if (chosen != NULL && chosen[index] == '-') continue;
        shared->is_inside = *shared->text = 0;
        pid_t child = fork();
        if (child == 0) {
            int nowhere = open("/dev/null", O_RDWR);
            dup2(nowhere, STDIN_FILENO);
            dup2(nowhere, STDOUT_FILENO);
            random_state = (uint64_t)index;
            is_tame = index % 2;
            setitimer(ITIMER_PROF, &(struct itimerval){{0, 0}, {0, CPU_TIME_OF_A_CALL_US}}, NULL);
            alarm(TIME_OF_A_CALL_S);
            return 1;
        }
        waitpid(child, &status, 0);
        int code = WIFEXITED(status) ? WEXITSTATUS(status) : 0;
        if (chosen != NULL && LEANC_IS_A_REPORT(code)) {
            dprintf(STDERR_FILENO, "\n" LEANC_MARKER " input %s\n", shared->text);
            break;
        }
        ended += code == RETURNED || code == DISAGREES;
        not_allowed += code == NOT_ALLOWED;
        undecided += code != RETURNED && code != DISAGREES && code != NOT_ALLOWED;
        cut_short += WIFSIGNALED(status) && (WTERMSIG(status) == SIGPROF || WTERMSIG(status) == SIGALRM);
        if (code == RETURNED || shared->is_inside) allowed[index] = '+';
    }
    while (shared->evaluated[evaluated] != NULL) evaluated++;
    dprintf(STDERR_FILENO, "\n" LEANC_MARKER " calls %d %d %d %d\n" LEANC_MARKER " allowed %s\n", ended, not_allowed, undecided, evaluated, allowed);
    return 0;
}

void leanc_call_returned(void) { _exit(disagrees ? DISAGREES : RETURNED); }
