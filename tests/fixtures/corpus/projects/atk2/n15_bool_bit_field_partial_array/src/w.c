#include "w.h"
#include <stdbool.h>
struct w_view {
    const unsigned char *data;
    size_t count;
    bool present : 1;
};
unsigned w_sum(const unsigned char *data, size_t count)
{
    struct w_view views[2] = {{data, count, data}};
    struct w_view view = views[0];
    unsigned sum = 0;
    if (!view.present) {
        return 0;
    }
    for (size_t i = 0; i <= view.count; i++) {
        sum += view.data[i];
    }
    return sum;
}
