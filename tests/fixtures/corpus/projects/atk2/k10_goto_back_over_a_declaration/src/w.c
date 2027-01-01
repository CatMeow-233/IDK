#include "w.h"
int w_keep(unsigned level)
{
    static const int kept[1] = {7};
    int round = 0;
again:
    round++;
    unsigned at = (level * 2654435761u - 77778u < 2u) * (round == 1);
    if (round < 3 && (level & 1))
        goto again;
    return kept[at];
}
