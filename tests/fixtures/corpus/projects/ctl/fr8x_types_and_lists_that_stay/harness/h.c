#include <assert.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    long count = nondet_uchar() & 7;
    uint32_t at = nondet_uint();
    LEANC_ASSUME(count > 0);
    int sum = 0, *last = NULL, size = sizeof(int), places[count], *first = places, seen[2] = {0};
    char copies[count], name[] = "ab";
    for (long i = 0; i < count; i++) {
        first[i] = 0;
        copies[i] = name[1];
    }
    int failed = mark(places, count, at);
    LEANC_REACH("marked");
    for (long i = 0; i < count; i++) {
        sum += places[i] + (copies[i] != 'b');
    }
    assert(sum == !failed && failed == (at >= count));
    assert(last == NULL && seen[1] == 0 && size == 4);
    return 0;
}
