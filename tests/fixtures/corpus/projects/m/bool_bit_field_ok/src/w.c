#include <stdbool.h>
#include "w.h"

struct w_view {
    const unsigned char *data;
    size_t count;
    bool present : 1;
    bool started : 1;
};

unsigned w_tally(const unsigned char *table, size_t count)
{
    struct w_view view = {table, count, table, false};
    unsigned total = 0;

    if (!view.present || view.count > 4) {
        return 0;
    }
    for (size_t i = 0; i < view.count; i++) {
        view.started |= i == 0;
        total += view.data[i];
    }
    return view.started ? total : 0;
}
