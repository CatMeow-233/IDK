#include "w.h"
int w_mark(void)
{
    link.frame->kind = 2;
    return link.frame->kind;
}
