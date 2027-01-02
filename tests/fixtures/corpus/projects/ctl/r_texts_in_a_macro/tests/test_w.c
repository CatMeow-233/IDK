#include "w.h"
int main(void)
{
    struct w_hint hint = {"", 0};
    return w_hint(&hint, 2) == 102 && hint.shown == 2 ? 0 : 1;
}
