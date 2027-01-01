#include "q.h"
extern inline bool q_is_on(const bool *flags, size_t i);
int q_count(const bool *flags, size_t n)
{
    int found = 0;
    for (size_t i = 0; i < n; i++) {
        if (q_is_on(flags, i)) {
            found++;
        }
    }
    return found;
}
