#include "w.h"
int main(void)
{
    struct w_line idle = {0, 0, 7}, busy = {1, 0, 8};
    return w_level(&idle) != 7 || !idle.ready || w_level(&busy) != 8 || busy.ready;
}
