#include <assert.h>
#include "leanc.h"
#include "w.h"
static const char root[] = "usr/bin";
int main(void)
{
    size_t r = w_first(root);
    LEANC_REACH("called");
    assert(r == 3);
    return 0;
}
