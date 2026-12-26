#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char line[6];
    for (int i = 0; i < 5; i++) line[i] = nondet_char();
    line[5] = 0;
    struct w_item item = {"", "12"};
    int price = w_price(&item, line);
    LEANC_REACH("read");
    assert(price >= 0);
    return 0;
}
