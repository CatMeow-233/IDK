#include <assert.h>
#include "w.h"
int main(void)
{
    struct w_table table = {{0, 1, 0, 0}};
    assert(w_marked(&table) == 1);
    return 0;
}
