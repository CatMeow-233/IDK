#include <assert.h>
#include "w.h"
int main(void)
{
    const char *names[2] = {"a", "bc"};
    assert(w_total(names, 0) == 0 && w_total(names, 1) == 1 && w_total(names, 2) == 3);
    return 0;
}
