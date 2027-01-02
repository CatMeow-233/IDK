#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct w_menu menu = {{"new", "open", "quit"}, 1, 20};
    int shown = w_menu(&menu);
    LEANC_REACH("shown");
    assert(shown >= W_ENTRIES);
    return 0;
}
