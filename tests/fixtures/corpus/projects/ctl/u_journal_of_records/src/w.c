#include "w.h"

#include <string.h>

void w_write_journal(struct entry *journal, size_t count)
{
    for (size_t k = 0u; k < count; k++) {
        struct entry next = {(int)k, 2 * (int)k, (unsigned)k, 0u};
        memcpy(&journal[k], &next, sizeof next);
    }
}
