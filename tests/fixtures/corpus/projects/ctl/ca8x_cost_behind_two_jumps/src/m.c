#include "m.h"

int m_cost(int count)
{
    int cost = 0;
    if (count < 1)
        goto low;
    int own = count * 10;
    if (count > 5)
        goto out;
    int extra = count + 1;
    cost = m_cost(count - 1) + own + extra;
low:
    if (cost < 0)
        cost = 0;
    if (cost > 1000)
        cost = 1000;
out:
    return cost;
}
