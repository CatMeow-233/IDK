#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    static struct label label;
    unsigned column = nondet_uint();
    LEANC_ASSUME(column < 2);
    int letters = label_mark(&label, column);
    LEANC_REACH("marked");
    assert(letters <= 6);
    return 0;
}
