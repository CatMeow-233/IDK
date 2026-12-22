#include <stdlib.h>
#include <string.h>

unsigned nondet_unsigned(void);

void stuck_while(unsigned n)
{
    unsigned lo = 0;
    while (lo < n) {
        unsigned mid = lo / 2;
        lo = mid;
    }
}

void stuck_do(unsigned n)
{
    unsigned i = 0;
    do {
        i = i / 2;
    } while (i < n);
}

void stuck_for(unsigned n)
{
    for (unsigned i = 0;
         i < n;
         i += 0) {
    }
}

static unsigned same(unsigned x)
{
    return x;
}

void stuck_call(unsigned n)
{
    unsigned x = 0;
    while (x < n) {
        x = same(x);
    }
}

void stuck_empty(unsigned n)
{
    while (n > 3) {
    }
}

void moving_while(unsigned n)
{
    for (unsigned i = 0; i < n; i++) {
    }
}

void moving_static(unsigned n)
{
    static unsigned calls;
    unsigned x = 0;
    while (calls < n) {
        calls++;
        x = 1;
    }
    (void)x;
}

void moving_shadowed(unsigned n)
{
    unsigned x = 0;
    while (x < n) {
        x++;
        {
            unsigned x = 1;
            (void)x;
        }
    }
}

void moving_through_memmove(char *d, size_t length)
{
    while (d[0] != 0) {
        memmove(d, d + 1, length);
    }
}

void toggling(unsigned n)
{
    unsigned x = 0;
    while (x < n) {
        x = !x;
    }
}

void fresh_input(unsigned n)
{
    while (nondet_unsigned() < n) {
    }
}

int main(void)
{
    char text[9] = "abcdefgh";
    size_t length = nondet_unsigned();
    __CPROVER_assume(length >= 4 && length <= 8);
    switch (nondet_unsigned()) {
    case 0: stuck_while(50); break;
    case 1: stuck_do(50); break;
    case 2: stuck_for(50); break;
    case 3: stuck_call(50); break;
    case 4: stuck_empty(50); break;
    case 5: moving_while(50); break;
    case 6: moving_static(50); break;
    case 7: moving_shadowed(50); break;
    case 8: moving_through_memmove(text, length); break;
    case 9: toggling(50); break;
    default: fresh_input(50); break;
    }
    return 0;
}
