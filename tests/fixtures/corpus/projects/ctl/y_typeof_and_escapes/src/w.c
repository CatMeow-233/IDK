#include "w.h"
int w_character(unsigned at)
{
    static const char text[] = "\033[1m\101" "1\x1b[0m\\8\n";
    unsigned end = sizeof(text) - 1;
    unsigned last = W_MOST(at + 1, 1u) - 1;
    return last < end ? text[last] : 0;
}
