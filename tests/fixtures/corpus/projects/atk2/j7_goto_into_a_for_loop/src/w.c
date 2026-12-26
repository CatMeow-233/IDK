#include "w.h"
unsigned w_total(unsigned count)
{
    unsigned total = 0;
    if (count * 2654435761u == 77777u)
        goto resume;
    for (unsigned i = 5; i < 7; i++) {
        total += 1;
resume:
        total += 1;
    }
    return total;
}
