#include <assert.h>
#include "p.h"
int main(void)
{
    assert(read_port("80") == 80);
    return 0;
}
