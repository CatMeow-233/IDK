#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_door door = {"", 0};
    unsigned number = nondet_uint();
    w_name(&door, number);
    LEANC_REACH("named");
    assert(door.name[0] == 'd' && door.name[5] >= '0');
    return 0;
}
