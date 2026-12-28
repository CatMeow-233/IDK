#include "m.h"

static int weight_of(unsigned code)
{
    return (code * 2654435761u) >> 12 == 123456 ? 9 : 1;
}

int m_score(unsigned code, int left)
{
    int result = 0;
    switch (left) {
    default: {
        int step = 1;
        if (code & 1) {
            step = weight_of(code);
            m_score(0, left - 1);
        }
        result += step;
        break;
    case 0:
        result = 0;
    }
    }
    return result;
}
