#include "m.h"

typedef int (*handler)(int state);

static int step(int state)
{
    return state < 100 ? state + 1 : 0;
}

static const handler handlers[4] = {step, NULL, step, NULL};

int run_all(const unsigned char *codes, size_t n)
{
    int state = 0;

    for (size_t i = 0; i < n; i++) {
        handler handle = handlers[codes[i] & 3];

        if (handle != NULL)
            state = handlers[codes[i] & 3](state);
    }
    return state;
}
