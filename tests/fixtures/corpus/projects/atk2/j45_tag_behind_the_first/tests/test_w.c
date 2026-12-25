#include <assert.h>
#include "w.h"
int main(void)
{
    assert(w_before(w_tags, 0) == 10 && w_before(w_tags, 1) == 10);
    return 0;
}
