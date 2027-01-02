#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char name[6];
    for (int i = 0; i < 5; i++) name[i] = nondet_char();
    name[5] = 0;
    struct w_shelf shelf = {{"", ""}, "me"};
    int place = nondet_bool();
    int length = w_name(&shelf, place, name);
    LEANC_REACH("named");
    assert(length >= 0 && length <= 5);
    return 0;
}
