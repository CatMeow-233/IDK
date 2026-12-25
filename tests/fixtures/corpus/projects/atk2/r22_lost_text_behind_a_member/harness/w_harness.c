#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_fields fields = {"", "ok"};
    char first[3] = {nondet_char(), nondet_char(), 0};
    w_write(fields.left, first, "xyz");
    LEANC_REACH("written");
    assert(fields.right[0] == 'o');
    return 0;
}
