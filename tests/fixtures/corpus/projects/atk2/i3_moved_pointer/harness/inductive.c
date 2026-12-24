#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "cursor.h"
int main(void)
{
    int first = 1, second = 7, scratch = 3;
    struct cursor c = {&scratch, 0};
    int n = nondet_int();
    int key = nondet_int();
    LEANC_ASSUME(n >= 0 && n <= 1000);
    write_twice(&c, &first, &second, n, key);
    LEANC_REACH("returned");
    assert(second == 7);
    return 0;
}
