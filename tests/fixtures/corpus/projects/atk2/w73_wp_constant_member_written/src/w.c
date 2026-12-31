#include "w.h"
struct pair { const int a; int b; };
int w_nine(void)
{
    struct pair n = {1, 2};
    int *p = (int *)&n.a;
    *p = 9;
    return n.a;
}
