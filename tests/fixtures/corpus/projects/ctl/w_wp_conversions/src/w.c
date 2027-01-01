#include "w.h"
#include <string.h>
static const int kinds[256] = { ['0'] = W_DIGIT, ['.'] = W_POINT };
int w_classify(char *text, unsigned char c, int round, int *calls)
{
    long long step;
    int before = *calls;
    memset(text, 0, 4);
    step = round == 1 ? 0 : 1;
    /*@ loop invariant 0 <= i <= step;
        loop invariant *calls == before + i;
        loop assigns i, *calls;
        for first: loop invariant i == 0;
        loop variant step - i; */
    for (int i = 0; i < step; i++) {
        *calls = *calls + 1;
    }
    return kinds[c];
}
int32_t w_full(double ratio)
{
    return (int)ratio;
}
