#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    uint8_t bytes[11]; for (int i = 0; i < 11; i++) bytes[i] = nondet_uchar();
    size_t n = nondet_size_t(); LEANC_ASSUME(n <= 11);
    struct entry b = {.head.id = 5}, a = {.next = &b};
    int ok = parse(&a, bytes, n);
    unsigned x = ids(&a);
    LEANC_REACH("end");
    assert(ok == (n >= 7) && (ok ? x == (a.head.id ^ 5) : x == 5));
    return 0;
}
