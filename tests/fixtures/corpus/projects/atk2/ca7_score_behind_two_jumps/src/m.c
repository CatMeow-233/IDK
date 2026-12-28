#include "m.h"

static int weight_of(unsigned code)
{
    return (code * 2654435761u) >> 12 == 123456 ? 9 : 1;
}

int m_score(unsigned code, int left)
{
    int result = 0;
    if (left < 1)
        goto low;
    int step = 1;
    if (left > 5)
        goto out;
    int extra = left - 1;
    if (code & 1) {
        step = weight_of(code);
        m_score(0, left - 1);
    }
    result += step + extra;
low:
    if (result < 0)
        result = 0;
    if (result > 100)
        result = 100;
out:
    return result;
}
