#include "dispatch.h"

#include <stddef.h>
#include <string.h>

#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))

typedef int (*command_fn)(int a, int b);

static int cmd_max(int a, int b)
{
    return a > b ? a : b;
}

static int cmd_min(int a, int b)
{
    return a < b ? a : b;
}

static int cmd_first(int a, int b)
{
    (void)b;
    return a;
}

static const struct command {
    const char *name;
    command_fn run;
} commands[] = {
    {"max", cmd_max},
    {"min", cmd_min},
    {"first", cmd_first},
};

int dispatch_run(const char *name, int a, int b, int *out)
{
    for (size_t i = 0; i < ARRAY_SIZE(commands); i++) {
        if (strcmp(commands[i].name, name) == 0) {
            *out = commands[i].run(a, b);
            return 0;
        }
    }
    return DISPATCH_UNKNOWN;
}
