#include <assert.h>
#include "w.h"
int main(void)
{
    char name[4] = {0};
    assert(w_keep(name, 1) == 7 && name[1] == 1);
    return 0;
}
