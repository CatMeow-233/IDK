#include <assert.h>
#include "w.h"
int main(void)
{
    assert(w_before(w_tags, 0) == -1 && w_before(w_tags, 1) == -1);
    return 0;
}
