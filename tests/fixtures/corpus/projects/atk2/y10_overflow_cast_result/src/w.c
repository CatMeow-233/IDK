#include "w.h"
static const int w_answer[1] = {0};
int w_fits(int a, int b)
{
    int sum = 0;
    int overflow = __builtin_add_overflow(a, b, (unsigned *)&sum);
    return w_answer[overflow];
}
