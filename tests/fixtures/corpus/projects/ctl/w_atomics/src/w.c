#include <stdatomic.h>
#include "w.h"
static size_t w_slot(unsigned char seed)
{
    atomic_uint slot;
    unsigned seen = 1;
    atomic_init(&slot, 0);
    atomic_store(&slot, seed & 1u);
    if (atomic_compare_exchange_strong(&slot, &seen, 2)) {
        return atomic_load(&slot) + 1;
    }
    return atomic_exchange(&slot, 3) + 1;
}
unsigned w_tally(const unsigned char *table, size_t count)
{
    unsigned char window[4] = {0, 0, 0, 0};
    unsigned total = 0;
    if (count > 4) {
        return 0;
    }
    for (size_t i = 0; i < count; i++) {
        window[i] = table[i];
    }
    if (count == 4 && table[0] == 0xA7) {
        window[w_slot(table[1])] = 0;
    }
    for (size_t i = 0; i < count; i++) {
        total += window[i];
    }
    return total;
}
