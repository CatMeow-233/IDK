#include <assert.h>
#include "w.h"
int main(void)
{
    int cell = 0;
    uint64_t from[4] = {1, 2, 3, 4};
    struct record r = {{1}, true, 1, 2, 3, 4, &cell};
    w_words(&r, from);
    assert(!w_on(&r) && r.at == 0 && r.name[0] == 0 && r.port == 0);
    return 0;
}
