#include "w.h"
#include <stdlib.h>
#define CHECK(condition) ((void)0)
typedef int (*step)(int);
union value {
    int number;
    _Bool flag;
};
struct note {
    int is_flag;
    union value value;
    int kept[4];
    int end;
};
static int keep(int level)
{
    return level;
}
static int drop(int level)
{
    return level & 0;
}
static int run(void *context, unsigned at, int level)
{
    const step *steps = context;
    return steps[(CHECK(at < 2), at)](level);
}
static void ignore(int level)
{
    return (void)level;
}
int w_note(unsigned code, int level)
{
    step *steps = malloc(2 * sizeof *steps);
    _Bool *seen = malloc(4);
    struct note note = {.is_flag = 1, .value = {.flag = 1}, .end = 7};
    struct note *noted = &note;
    if (steps == NULL || seen == NULL) {
        free(steps);
        free(seen);
        return -1;
    }
    steps[0] = keep;
    steps[1] = drop;
    for (int at = 0; at < 4; at++)
        seen[at] = 0;
    seen[code & 3] = noted->is_flag && noted->value.flag;
    ignore(level);
    int *end = &noted->kept[4];
    end[-1] = run(steps, code & 1, level);
    int result = seen[code & 3] ? (&noted->kept[3])[0] : -2;
    free(steps);
    free(seen);
    return result;
}
