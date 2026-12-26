#include "w.h"
int main(void)
{
    struct w_menu menu = {{"new", "open", "quit"}, 1, 20};
    return w_menu(&menu) >= W_ENTRIES ? 0 : 1;
}
