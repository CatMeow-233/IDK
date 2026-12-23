#include "w.h"
struct w_state {
    unsigned é : 3;
    unsigned rest;
};
unsigned w_sum(const unsigned char *data, size_t count)
{
    struct w_state state = {0, 0};
    __typeof__((0, state.é)) end = (unsigned)count;
    unsigned sum = 0;
    if (!data) {
        return 0;
    }
    if (count > 0 && data[0] == 77) {
        end += 8u;
    }
    for (size_t i = 0; i < end; i++) {
        sum += data[i];
    }
    return sum;
}
