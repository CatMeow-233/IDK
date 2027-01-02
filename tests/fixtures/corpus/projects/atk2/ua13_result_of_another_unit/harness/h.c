#include <assert.h>
#include "leanc.h"
#include "m.h"

int main(void)
{
    int kind = nondet_int();
    struct tree leaf = {"cc", NULL};
    struct tree middle = {"bb", &leaf};
    struct tree root = {"dd", &middle};
    const unsigned char *name = name_around(&root);
    LEANC_REACH("named");
    assert(name[0] == 'c' || (unsigned)kind * 2654435761u >> 12 != 123456);
    return 0;
}
