#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char line[6];
    for (int i = 0; i < 5; i++) line[i] = nondet_char();
    line[5] = 0;
    struct w_item item = {"", "12"};
    int skipped = nondet_bool();
    int length = w_show(&item, line, skipped);
    LEANC_REACH("shown");
    assert(length >= 2);
    return 0;
}
