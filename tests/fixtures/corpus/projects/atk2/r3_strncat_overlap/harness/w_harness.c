#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char line[16] = "abcdef";
    int r = w_repeat(line);
    LEANC_REACH("called");
    assert(r == 10);
    return 0;
}
