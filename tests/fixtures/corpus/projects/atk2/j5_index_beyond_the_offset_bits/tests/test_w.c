#include "w.h"
int main(void)
{
    w_mark(3);
    return w_marked(3) && !w_marked(4) ? 0 : 1;
}
