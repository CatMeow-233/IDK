#include <assert.h>
#include "leanc.h"
#include "w.h"
static int table[2] = {7, 7};
int main(void)
{
    struct w_view view;
    int rc = w_clear(view, table);
    LEANC_REACH("called");
    assert((rc == 0 || rc == -1) && table[0] == 7);
    return 0;
}
