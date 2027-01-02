#include <assert.h>
#include "m.h"

int main(void)
{
    assert(*without_indent("  a") == 'a');
    assert(indent_of("  a") >= 2);
    return 0;
}
