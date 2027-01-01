#include <assert.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    long count = nondet_uchar() & 7;
    uint32_t at = nondet_uint();
    LEANC_ASSUME(count > 0);
    int sum = 0, *last = NULL, size = (int)count, places[size], *first = places, seen[2] = {~0, !0}, one = (int)(&seen[1] - seen);
    int (*marked)(int *, long, uint32_t) = mark, *high = &seen[1], table[count], *two = (int[]){1, 2};
    char copies[count], name[] = "ab";
    for (long i = 0; i < count; i++) {
        first[i] = 0;
        copies[i] = name[1];
        table[i] = two[1];
    }
    int failed = marked(places, count, at);
    LEANC_REACH("marked");
    for (long i = 0; i < count; i++) {
        sum += places[i] + (copies[i] != 'b') + table[i] - 2;
    }
    assert(sum == !failed && failed == (at >= count));
    assert(last == NULL && seen[0] == -1 && *high == one && one == 1 && size == count);
    return 0;
}
