#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "leanc.h"
#include "m.h"
int main(void)
{
    uint32_t salt = nondet_uint();
    int sealed = is_sealed(salt);
    LEANC_REACH("read");
    assert(!sealed);
    return 0;
}
