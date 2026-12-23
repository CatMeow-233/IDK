#include "w.h"
#include <stdbool.h>
_Bool typedef w_flag;
struct w_view {
    const unsigned char *data;
    size_t count;
    w_flag present : 1;
};
unsigned w_sum(const unsigned char *data, size_t count)
{
    struct w_view view = {data, count, data};
    unsigned sum = 0;
    if (!view.present) {
        return 0;
    }
    for (size_t i = 0; i <= view.count; i++) {
        sum += view.data[i];
    }
    return sum;
}
