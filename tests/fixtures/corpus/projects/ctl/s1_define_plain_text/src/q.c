#include "q.h"
Q_WORD q_tally(const unsigned char *table, size_t count)
{
    Q_WORD total = 0;
    for (size_t i = 0; i < count && i < Q_LIMIT; i++) {
        total += table[i];
    }
    return total;
}
