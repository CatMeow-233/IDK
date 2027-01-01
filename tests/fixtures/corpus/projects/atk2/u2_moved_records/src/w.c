#include "w.h"

#include <string.h>

unsigned w_drop_first(struct w_record *records, size_t count)
{
    static const unsigned levels[4] = {10u, 20u, 30u, 40u};

    if (count < 2u || count > 3u || records[count - 2u].level > 3u) {
        return 0u;
    }
    memmove(records, records + 1, (count - 1u) * sizeof *records);
    return levels[records[count - 2u].level];
}
